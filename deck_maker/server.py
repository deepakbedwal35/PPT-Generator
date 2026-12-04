"""HTTP request handler and server setup."""

from __future__ import annotations

import base64
import binascii
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import posixpath
from urllib.parse import unquote
import threading

from deck_maker.compiler import compile_latex
from deck_maker.compiler import beamer_source
from deck_maker.config import MAX_PDF, MAX_SOURCE_PDF, MAX_SOURCE_TEXT, PPTX_TYPE, PUBLIC, settings
from deck_maker.content import normalize_content, render_deck
from deck_maker.converter import convert_pdf
from deck_maker.exceptions import AppError
from deck_maker.diagram import diagrams_available, generate_diagram, slide_summary
from deck_maker.generator import call_gemini, generate_deck
from deck_maker.trace import Trace
from deck_maker.image_search import decode_images, encode_images, fetch_slide_images_with_credits, search_images

COMPILE_LOCK = threading.Lock()
SEARCH_LIMIT = threading.BoundedSemaphore(4)  # per-slide image searches running at once
DIAGRAM_LIMIT = threading.BoundedSemaphore(2)  # diagrams being drawn at once (LLM call + pdflatex)
GROUNDED_LIMIT = threading.BoundedSemaphore(2)  # PDF indexing is CPU- and API-heavy


def decode_source_pdf(payload: dict) -> tuple[bytes | None, str]:
    """Optional reference PDF sent as base64 in the generate request."""
    encoded = payload.get("sourcePdf")
    if not encoded:
        return None, ""
    if not isinstance(encoded, str):
        raise AppError(HTTPStatus.BAD_REQUEST, "sourcePdf must be a base64 string.")
    try:
        data = base64.b64decode(encoded.split(",", 1)[-1], validate=True)
    except (binascii.Error, ValueError) as error:
        raise AppError(HTTPStatus.BAD_REQUEST, "sourcePdf is not valid base64.") from error
    if len(data) > MAX_SOURCE_PDF:
        raise AppError(
            HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
            f"Reference PDFs must be {MAX_SOURCE_PDF // (1024 * 1024)} MB or smaller.",
        )
    name = payload.get("sourceName")
    name = name.strip()[:120] if isinstance(name, str) else ""
    return data, name or "uploaded document"


def decode_source_text(payload: dict) -> str | None:
    """Optional pasted source text (notes, an article, a chapter) to build the deck from."""
    text = payload.get("sourceText")
    if text in (None, ""):
        return None
    if not isinstance(text, str):
        raise AppError(HTTPStatus.BAD_REQUEST, "sourceText must be a string.")
    if len(text) > MAX_SOURCE_TEXT:
        raise AppError(
            HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
            f"Pasted text must be {MAX_SOURCE_TEXT:,} characters or fewer.",
        )
    return text if text.strip() else None


def clear_missing_images(content: dict, images: dict[str, bytes]) -> bool:
    """Drop image slots that no image was found for, so the editor shows what the slides show."""
    found = {name.rsplit(".", 1)[0] for name in images}
    changed = False
    for slide in content["slides"]:
        if slide["image"] and slide["image"]["name"] not in found:
            slide["image"] = None
            changed = True
    return changed


def apply_image_credits(content: dict, credits: dict[str, str]) -> None:
    """Put each found image's credit line (author, license) on its slide."""
    for slide in content["slides"]:
        if slide["image"] and credits.get(slide["image"]["name"]):
            slide["image"]["credit"] = credits[slide["image"]["name"]][:120]


def _short_text(payload: dict, key: str, limit: int) -> str:
    value = payload.get(key)
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


CONVERT_LOCK = threading.Lock()


class Handler(SimpleHTTPRequestHandler):
    """HTTP request handler for static assets and API routes."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(PUBLIC), **kwargs)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; "
            "form-action 'self' https://www.overleaf.com; "
            "frame-ancestors 'none'; base-uri 'none'",
        )
        super().end_headers()

    def send_json(self, status: int, data: dict):
        encoded = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def read_body(self, expected: str, maximum: int) -> bytes:
        if self.headers.get_content_type() != expected:
            raise AppError(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, f"Send {expected}.")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise AppError(400, "Invalid Content-Length.") from error
        if length < 0:
            raise AppError(400, "Invalid Content-Length.")
        if length > maximum:
            raise AppError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "The request is too large.")
        return self.rfile.read(length)

    def read_json(self, max_size: int = 256 * 1024) -> dict:
        try:
            value = json.loads(self.read_body("application/json", max_size))
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise AppError(HTTPStatus.BAD_REQUEST, "Send a valid JSON object.") from error
        if not isinstance(value, dict):
            raise AppError(HTTPStatus.BAD_REQUEST, "Send a valid JSON object.")
        return value

    def do_GET(self):
        endpoint = self.path.split("?", 1)[0]
        if endpoint == "/api/config":
            self.send_json(HTTPStatus.OK, settings())
            return
        if endpoint.startswith("/api/"):
            self.send_json(404, {"error": "Endpoint not found."})
            return
        if not (PUBLIC / "index.html").is_file():
            message = b"The frontend is not built. Run: cd frontend && npm install && npm run build\n"
            self.send_response(HTTPStatus.SERVICE_UNAVAILABLE)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(message)))
            self.end_headers()
            self.wfile.write(message)
            return
        # The React app handles its own routes (/source, /privacy, ...): any path without a file
        # extension that is not a real file gets index.html.
        relative = unquote(endpoint).lstrip("/")
        if "." not in posixpath.basename(relative) and not (PUBLIC / relative).is_file():
            self.path = "/index.html"
        super().do_GET()

    def do_POST(self):
        try:
            # Reject cross-origin browser calls to this compiler
            origin = self.headers.get("Origin")
            host = self.headers.get("Host", "")
            if origin and origin not in (f"http://{host}", f"https://{host}"):
                raise AppError(403, "Cross-origin requests are not allowed.")

            endpoint = self.path.split("?", 1)[0]
            if endpoint == "/api/latex":
                payload = self.read_json(max_size=MAX_SOURCE_PDF * 4 // 3 + 4 * MAX_SOURCE_TEXT + 64 * 1024)
                include_images = bool(payload.get("includeImages"))
                source_pdf, source_name = decode_source_pdf(payload)
                source_text = decode_source_text(payload)
                if source_pdf and source_text:
                    raise AppError(HTTPStatus.BAD_REQUEST, "Use either a reference PDF or pasted text, not both.")
                title_page = payload.get("titlePage")
                grounded = bool(source_pdf or source_text)
                if grounded and not GROUNDED_LIMIT.acquire(blocking=False):
                    raise AppError(429, "Another deck is being built from source material. Try again shortly.")
                brief = payload.get("brief")
                trace = Trace(topic=brief if isinstance(brief, str) else "")
                try:
                    deck = generate_deck(
                        payload.get("brief"),
                        payload.get("slideCount"),
                        include_images=include_images,
                        source_pdf=source_pdf,
                        source_name=source_name,
                        source_text=source_text,
                        title_page=title_page if isinstance(title_page, dict) else None,
                        trace=trace,
                        allow_off_topic=payload.get("allowOffTopic") is True,
                    )
                except AppError:
                    trace.save()  # the log shows how far generation got before the error
                    raise
                finally:
                    if grounded:
                        GROUNDED_LIMIT.release()
                latex_source, images = deck.latex, {}
                if include_images:
                    taken = {int(name[3:].split(".")[0]) for name in deck.images}
                    found, credits = fetch_slide_images_with_credits(latex_source, skip=taken)
                    images = {**found, **deck.images}
                    apply_image_credits(deck.content, credits)
                    wanted = [s["image"]["query"] for s in deck.content["slides"] if s["image"]]
                    clear_missing_images(deck.content, images)
                    latex_source = render_deck(deck.content)
                    trace.note((6, 0), "6. Pictures", "\n".join(
                        [f"{len(images)} of {len(wanted)} picture slots filled "
                         f"({len(deck.images)} from the PDF or drawn diagrams, {len(found)} from web search)."]
                        + [f"- {name}: {credits.get(name.rsplit('.', 1)[0], 'from the PDF or a drawn diagram')}"
                           for name in sorted(images)]
                    ))
                elif clear_missing_images(deck.content, images):
                    latex_source = render_deck(deck.content)
                trace.save()
                response_data: dict = {"latex": latex_source, "content": deck.content, "trace": trace.render()}
                if trace.path:
                    response_data["traceFile"] = trace.path.name
                if deck.partial:
                    response_data["partial"] = True
                    response_data["warning"] = deck.warning
                if images:
                    response_data["images"] = encode_images(images)
                self.send_json(HTTPStatus.OK, response_data)
                return

            if endpoint == "/api/images/search":
                payload = self.read_json()
                query = _short_text(payload, "query", 120)
                if not query:
                    raise AppError(HTTPStatus.BAD_REQUEST, "Type what the picture should show.")
                page = payload.get("page", 1)
                page = page if type(page) is int and 1 <= page <= 10 else 1
                if not SEARCH_LIMIT.acquire(timeout=30):
                    raise AppError(429, "Too many image searches at once. Try again shortly.")
                try:
                    results = search_images(query, _short_text(payload, "topic", 200), page)
                finally:
                    SEARCH_LIMIT.release()
                self.send_json(HTTPStatus.OK, {"results": [
                    {"image": base64.b64encode(r["data"]).decode(), "ext": r["ext"], "credit": r["credit"][:120]}
                    for r in results
                ]})
                return

            if endpoint == "/api/images/diagram":
                payload = self.read_json()
                if not diagrams_available():
                    raise AppError(503, "Drawing diagrams needs an AI key, a LaTeX compiler and Poppler on the server.")
                if not DIAGRAM_LIMIT.acquire(blocking=False):
                    raise AppError(429, "Another diagram is being drawn. Try again shortly.")
                try:
                    png, code = generate_diagram(
                        _short_text(payload, "description", 500),
                        slide_summary(payload.get("slide")),
                        _short_text(payload, "deckTitle", 200),
                        call_gemini,
                    )
                finally:
                    DIAGRAM_LIMIT.release()
                self.send_json(HTTPStatus.OK, {"image": base64.b64encode(png).decode(), "ext": "png", "code": code})
                return

            if endpoint == "/api/render":
                payload = self.read_json(max_size=2 * 1024 * 1024)
                content = normalize_content(payload.get("content"))
                self.send_json(HTTPStatus.OK, {"latex": beamer_source(render_deck(content)), "content": content})
                return

            if endpoint == "/api/compile":
                payload = self.read_json(max_size=16 * 1024 * 1024)
                images = None
                if payload.get("images") and isinstance(payload["images"], dict):
                    images = decode_images(payload["images"])
                if not COMPILE_LOCK.acquire(blocking=False):
                    raise AppError(429, "Another deck is compiling. Try again shortly.")
                try:
                    pdf = compile_latex(payload.get("latex"), images=images)
                finally:
                    COMPILE_LOCK.release()
                self.send_binary(HTTPStatus.OK, "application/pdf", pdf)
                return

            if endpoint == "/api/pptx":
                if not CONVERT_LOCK.acquire(blocking=False):
                    raise AppError(HTTPStatus.TOO_MANY_REQUESTS, "Another deck is exporting. Try again in a moment.")
                try:
                    previews, pptx = convert_pdf(self.read_body("application/pdf", MAX_PDF))
                finally:
                    CONVERT_LOCK.release()
                if self.headers.get("Accept") == "application/json":
                    self.send_json(
                        HTTPStatus.OK,
                        {"slides": previews, "pptx": base64.b64encode(pptx).decode()},
                    )
                else:
                    self.send_binary(
                        HTTPStatus.OK,
                        PPTX_TYPE,
                        pptx,
                        {"Content-Disposition": 'attachment; filename="deck.pptx"'},
                    )
                return

            raise AppError(HTTPStatus.NOT_FOUND, "Page or endpoint not found.")
        except AppError as error:
            body = {"error": error.message}
            if error.code:
                body["code"] = error.code
            self.send_json(error.status, body)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            logging.exception("Request failed")
            self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "The app could not complete the request."})

    def send_binary(self, status: int, content_type: str, data: bytes, headers: dict[str, str] | None = None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt: str, *args):
        print(f"{self.address_string()} - {fmt % args}")


def create_server(host: str = "127.0.0.1", port: int = 3000) -> ThreadingHTTPServer:
    """Create a configured ThreadingHTTPServer instance."""
    return ThreadingHTTPServer((host, port), Handler)
