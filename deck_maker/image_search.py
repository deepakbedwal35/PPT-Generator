"""Image search and download from Wikimedia Commons and Openverse (no API keys required).

Openverse adds Creative Commons images from Flickr, museums and other collections. Every result
carries a short credit line (author and license), shown under the picture on the slide.
"""

from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
import html
import json
import re
import threading
import urllib.error
import urllib.parse
import urllib.request

_USER_AGENT = "DeckMaker/1.0 (PowerPoint slide generator)"

# Wikimedia Commons has no safe-search switch, so explicit or adult images are
# screened out by checking each file's title, description and categories.
_UNSAFE_TERMS = (
    "nude", "nudes", "nudity", "naked", "nakedness", "topless", "bottomless", "undressed",
    "sex", "sexual", "sexuality", "sexy", "intercourse", "coitus", "erotic", "erotica",
    "porn", "porno", "pornography", "pornographic", "hentai", "fetish", "bdsm", "bondage",
    "nsfw", "explicit", "xxx", "adult content", "adult film", "adult model",
    "genital", "genitals", "genitalia", "penis", "penises", "vagina", "vaginal", "vulva",
    "testicle", "testicles", "scrotum", "anus", "anal", "breast", "breasts", "nipple",
    "nipples", "buttocks", "masturbation", "masturbating", "orgasm", "ejaculation",
    "semen", "erection", "phallus", "phallic", "lingerie", "striptease", "stripper",
    "prostitution", "prostitute", "brothel", "playboy", "corpse", "corpses",
)
_UNSAFE_RE = re.compile(r"\b(?:" + "|".join(re.escape(t) for t in _UNSAFE_TERMS) + r")\b", re.IGNORECASE)
# Terms excluded in the search itself, so fewer unsafe files come back at all.
_QUERY_EXCLUSIONS = " ".join(f"-{t}" for t in ("nude", "naked", "nudity", "sex", "erotic", "porn", "genitalia"))


def is_unsafe_text(text: str) -> bool:
    """Return True if text contains a term that marks an image as explicit or adult."""
    return bool(_UNSAFE_RE.search(text.replace("_", " ")))


def _is_safe_page(page: dict) -> bool:
    """Check a Commons file's title, description and categories for explicit content."""
    info = (page.get("imageinfo") or [{}])[0]
    meta = info.get("extmetadata") or {}
    fields = [page.get("title", "")]
    for key in ("Categories", "ImageDescription", "ObjectName", "Restrictions"):
        fields.append(str((meta.get(key) or {}).get("value", "")))
    return not is_unsafe_text(" ".join(fields))


def _stem(word: str) -> str:
    """Crude stem so 'turbines' matches 'turbine' and 'solar' matches 'solar'."""
    word = word.lower()
    for suffix in ("ies", "es", "s", "ing", "ed"):
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            word = word[: -len(suffix)]
            break
    return word[:6]


# Words that describe the kind of picture, not its subject; they never count as a match.
_GENERIC_IMAGE_WORDS = {
    "diagram", "diagrams", "chart", "charts", "graph", "graphs", "plot", "plots", "illustration",
    "schematic", "photo", "photograph", "image", "picture", "figure", "visualization", "visualisation",
    "infographic", "drawing", "example", "process", "structure",
}


def _subject_words(text: str) -> set[str]:
    return {
        _stem(w) for w in _keywords(text).split()
        if len(w) > 2 and w.lower() not in _GENERIC_IMAGE_WORDS
    }


def _page_words(page: dict) -> set[str]:
    """Stemmed words from a Commons file's title, description and categories."""
    info = (page.get("imageinfo") or [{}])[0]
    meta = info.get("extmetadata") or {}
    text = " ".join(
        [page.get("title", "")]
        + [str((meta.get(k) or {}).get("value", "")) for k in ("Categories", "ImageDescription", "ObjectName")]
    )
    return {_stem(w) for w in re.findall(r"[A-Za-z]+", re.sub(r"<[^>]+>", " ", text.replace("_", " ")))}


def _relevance(page_words: set[str], focus: str) -> float:
    """Share of the focus phrase's subject words that appear in the file's text."""
    words = _subject_words(focus)
    return len(words & page_words) / len(words) if words else 0.0


# Files that match the words but make poor slide pictures: a postage stamp of an X-ray machine, a
# coin, a logo, a scanned book page. Commons often ranks them first, and their categories ("X-ray
# machines on stamps") match a query fully, so they are left out.
_POOR_PICTURE_RE = re.compile(
    r"\b(?:stamps?|postage|philatel\w*|colnect|coins?|banknotes?|postcards?|logos?|coats? of arms|"
    r"scans from the internet archive|book images|warning signs?|signage)\b",
    re.IGNORECASE,
)
# Weaker matches, ranked lower but kept: street photos (often a building or a truck outside),
# military press photos (a person at work, with a long caption naming every piece of equipment),
# files with broken links.
_WEAK_PICTURE_RE = re.compile(
    r"geograph\.org\.uk|images from geograph|files with broken file links|"
    r"\bPD US (?:Military|Navy|Army|Air Force|Marines)\b|\bUS ?(?:Navy|Army|Air Force|Marine Corps)\b|\bUSAF\b",
    re.IGNORECASE,
)
_GOOD_PICTURE_RE = re.compile(r"featured pictures|quality images|valued images", re.IGNORECASE)


def _title_words(title: str) -> set[str]:
    return {_stem(w) for w in re.findall(r"[A-Za-z]+", re.sub(r"^File:", "", title).replace("_", " "))}


def _rank(focus: str, score: float, title: str, labels: str) -> float | None:
    """Ranking score for a result that passed the relevance gate, or None to drop it.

    Many results match every query word somewhere in their categories, so they tie on `score`.
    The tie is broken by how much of the subject the title itself names, by quality badges, and
    by pushing weak sources down: otherwise the search engine's own order decides, and it often
    puts a stamp or a truck with 'Medical Imaging' painted on it first."""
    if _POOR_PICTURE_RE.search(f"{title} {labels}"):
        return None
    rank = score + 0.5 * _relevance(_title_words(title), focus)
    if _GOOD_PICTURE_RE.search(labels):
        rank += 0.3
    if _WEAK_PICTURE_RE.search(f"{title} {labels}"):
        rank -= 0.4
    return rank


def _min_relevance(focus: str) -> float:
    """Up to two subject words must all match; longer phrases need two thirds of them."""
    return 1.0 if len(_subject_words(focus)) <= 2 else 0.66


_IMAGE_MIMES = ("image/jpeg", "image/png", "image/svg+xml")


def search_candidates(query: str, focus: str | None = None, context: str = "") -> list[str]:
    """Search Wikimedia Commons and return thumbnail URLs of safe, relevant images, best first.

    Relevance is judged against `focus` (the slide's own words). When `context` is given (the
    deck topic), a result must also mention at least one of its words, so a generic slide
    title like 'Weight Updates' cannot pull in a picture of bathroom scales.
    """
    return [found.url for found in wikimedia_results(query, focus, context)]


@dataclass(frozen=True)
class Found:
    url: str
    credit: str


def _plain(text: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", html.unescape(text)).split())


def _wikimedia_credit(page: dict) -> str:
    meta = ((page.get("imageinfo") or [{}])[0].get("extmetadata")) or {}
    artist = re.sub(r"\bUser:\s*", "", _plain(str((meta.get("Artist") or {}).get("value", ""))))
    artist = re.split(r"\s*[:(;]\s*", artist)[0][:50].strip(" ,")
    license_name = _plain(str((meta.get("LicenseShortName") or {}).get("value", "")))[:40]
    parts = [p for p in (artist, license_name) if p]
    return ", ".join(parts + ["Wikimedia Commons"])


def wikimedia_results(
    query: str, focus: str | None = None, context: str = "", offset: int = 0, min_relevance: float | None = None
) -> list[Found]:
    """Safe, relevant Commons images for a query, best first (see search_candidates)."""
    focus = focus or query
    if not query.strip() or is_unsafe_text(query) or not _subject_words(focus):
        return []
    params = urllib.parse.urlencode({
        "action": "query",
        "generator": "search",
        "gsrsearch": f"{query} {_QUERY_EXCLUSIONS}",
        "gsrnamespace": "6",
        "prop": "imageinfo",
        "iiprop": "url|mime|extmetadata",
        "iiextmetadatafilter": "Categories|ImageDescription|ObjectName|Restrictions|Artist|LicenseShortName",
        "iiurlwidth": "800",
        "format": "json",
        "gsrlimit": "15",
        "gsroffset": str(offset),
    })
    request = urllib.request.Request(
        f"https://commons.wikimedia.org/w/api.php?{params}",
        headers={"User-Agent": _USER_AGENT},
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            data = json.load(response)
        pages = data.get("query", {}).get("pages", {})
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, KeyError, AttributeError):
        return []
    threshold = _min_relevance(focus) if min_relevance is None else min_relevance
    context_words = _subject_words(context)
    scored: list[tuple[float, int, Found]] = []
    for page in pages.values():
        info = (page.get("imageinfo") or [{}])[0]
        thumb = info.get("thumburl")
        if not thumb or info.get("mime", "") not in _IMAGE_MIMES or not _is_safe_page(page):
            continue
        words = _page_words(page)
        if context_words and not context_words & words:
            continue
        score = _relevance(words, focus)
        if score >= threshold and score > 0:
            meta = info.get("extmetadata") or {}
            labels = " ".join(str((meta.get(k) or {}).get("value", "")) for k in ("Categories", "ObjectName"))
            rank = _rank(focus, score, page.get("title", ""), labels)
            if rank is not None:
                scored.append((-rank, page.get("index", 999), Found(thumb, _wikimedia_credit(page))))
    return [found for _, _, found in sorted(scored, key=lambda item: item[:2])]


_LICENSE_NAMES = {"cc0": "CC0", "pdm": "Public domain"}


def _openverse_credit(item: dict) -> str:
    license_code = str(item.get("license") or "").lower()
    if license_code in _LICENSE_NAMES:
        license_name = _LICENSE_NAMES[license_code]
    else:
        license_name = f"CC {license_code.upper()} {item.get('license_version') or ''}".strip()
    creator = _plain(str(item.get("creator") or ""))[:60]
    source = str(item.get("source") or item.get("provider") or "").replace("_", " ").title()
    return ", ".join(p for p in (creator, license_name, source) if p)


def openverse_results(
    query: str, focus: str | None = None, context: str = "", page: int = 1, min_relevance: float | None = None
) -> list[Found]:
    """Safe, relevant Creative Commons images from Openverse (Wikimedia's own files are skipped,
    because Commons is searched directly)."""
    focus = focus or query
    if not query.strip() or is_unsafe_text(query) or not _subject_words(focus):
        return []
    params = urllib.parse.urlencode({"q": query, "page_size": "20", "page": str(page), "mature": "false"})
    request = urllib.request.Request(
        f"https://api.openverse.org/v1/images/?{params}", headers={"User-Agent": _USER_AGENT}
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            items = json.load(response).get("results") or []
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, AttributeError):
        return []
    threshold = _min_relevance(focus) if min_relevance is None else min_relevance
    context_words = _subject_words(context)
    scored: list[tuple[float, int, Found]] = []
    for position, item in enumerate(items):
        if not isinstance(item, dict) or item.get("mature") or item.get("source") == "wikimedia":
            continue
        tags = " ".join(str(t.get("name", "")) for t in item.get("tags") or [] if isinstance(t, dict))
        text = f"{item.get('title') or ''} {tags}"
        if is_unsafe_text(text) or (item.get("filetype") or "jpg").lower() not in ("jpg", "jpeg", "png"):
            continue
        url = item.get("thumbnail") or item.get("url")
        if not url:
            continue
        words = {_stem(w) for w in re.findall(r"[A-Za-z]+", text)}
        if context_words and not context_words & words:
            continue
        score = _relevance(words, focus)
        if score >= threshold and score > 0:
            rank = _rank(focus, score, str(item.get("title") or ""), tags)
            if rank is not None:
                scored.append((-rank, position, Found(url, _openverse_credit(item))))
    return [found for _, _, found in sorted(scored, key=lambda item: item[:2])]


def find_images(
    query: str, focus: str | None = None, context: str = "", page: int = 1, min_relevance: float | None = None
) -> list[Found]:
    """Commons results first, then Openverse, without duplicates. Both are searched in parallel."""
    with ThreadPoolExecutor(max_workers=2) as pool:
        commons = pool.submit(wikimedia_results, query, focus, context, (page - 1) * 15, min_relevance)
        openverse = pool.submit(openverse_results, query, focus, context, page, min_relevance)
        results = commons.result() + openverse.result()
    seen: set[str] = set()
    return [f for f in results if not (f.url in seen or seen.add(f.url))]


def search_wikimedia(query: str) -> str | None:
    """Return the best safe, relevant Commons thumbnail URL for a query, or None."""
    results = search_candidates(query)
    return results[0] if results else None


def download_image(url: str) -> bytes | None:
    """Download image bytes from a URL (max 5 MB)."""
    try:
        request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.read(5 * 1024 * 1024)
    except (urllib.error.URLError, TimeoutError):
        return None


def extract_frame_titles(latex: str) -> dict[int, str]:
    """Extract frame numbers (1-indexed) and their cleaned titles from Beamer LaTeX."""
    frames: dict[int, str] = {}
    for i, match in enumerate(re.finditer(r"\\begin\s*\{frame\}", latex), 1):
        rest = latex[match.end():]
        title_match = re.match(r"\s*(?:\[[^\]]*\]\s*)?\{([^}]*)\}", rest)
        if not title_match:
            frametitle = re.search(r"\\frametitle\s*\{([^}]*)\}", rest[:500])
            raw = frametitle.group(1) if frametitle else ""
        else:
            raw = title_match.group(1)
        clean = re.sub(r"\\[a-zA-Z]+(?:\[[^\]]*\])?\{([^}]*)\}", r"\1", raw)
        clean = re.sub(r"[\\{}$~]", "", clean).strip()
        if clean:
            frames[i] = clean
    return frames


def extract_image_hints(latex: str) -> dict[int, str]:
    """Map frame numbers to the '% image: ...' search phrase written inside that frame."""
    """Map frame numbers to the '% image: ...' search phrase written inside that frame.

    A hint is kept only if at least one of its subject words appears in the slide's own text
    or the deck title, which rejects metaphors such as 'car dashboard' on a slide about weights.
    """
    hints: dict[int, str] = {}
    title_match = re.search(r"\\title\s*(?:\[[^\]]*\])?\s*\{([^}]*)\}", latex)
    deck_title = title_match.group(1) if title_match else ""
    starts = [m.end() for m in re.finditer(r"\\begin\s*\{frame\}", latex)]
    for i, start in enumerate(starts, 1):
        end = latex.find("\\end{frame}", start)
        body = latex[start : end if end != -1 else None]
        match = re.search(r"%\s*image\s*:\s*([^\n]+)", body, re.IGNORECASE)
        if not match:
            continue
        hint = " ".join(re.sub(r"[^A-Za-z0-9 \-']", " ", match.group(1)).split())
        slide_text = re.sub(r"(?<!\\)%[^\n]*", " ", body) + " " + deck_title
        if hint and _subject_words(hint) & _subject_words(slide_text):
            hints[i] = hint
    return hints


def image_references(latex: str) -> list[int]:
    """Find which imgN placeholders are referenced in \\includegraphics commands."""
    return sorted(
        int(m.group(1))
        for m in re.finditer(r"\\includegraphics(?:\[[^\]]*\])?\{img(\d+)(?:\.\w+)?\}", latex)
    )


_STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "to", "in", "on", "for", "with", "by", "is", "are", "how", "what",
    "why", "introduction", "overview", "key", "main", "basic", "basics", "summary", "example", "examples",
    "part", "our", "your", "its", "their", "about", "into", "from",
    # Abstract slide-title words that match unrelated images on Commons.
    "benefits", "benefit", "advantages", "disadvantages", "challenges", "challenge", "future", "outlook",
    "impact", "impacts", "importance", "role", "conclusion", "conclusions", "applications", "application",
    "types", "uses", "use", "trends", "solutions", "issues", "problems", "approach", "approaches",
    "concepts", "concept", "understanding", "exploring", "case", "study", "studies", "today", "modern",
    "current", "new", "next", "steps", "why", "when", "where", "who", "vs", "versus",
}


def _keywords(text: str) -> str:
    words = re.findall(r"[A-Za-z][A-Za-z\-']+", text)
    return " ".join(w for w in words if w.lower() not in _STOPWORDS)


def deck_topic(latex: str) -> str:
    """Return the cleaned \\title{} of the document, used to give slide searches context."""
    match = re.search(r"\\title\s*(?:\[[^\]]*\])?\s*\{([^}]*)\}", latex)
    return _keywords(match.group(1)) if match else ""


def _queries(hint: str, title: str, topic: str) -> list[tuple[str, str, str]]:
    """(query, focus, context) triples, most specific first.

    The slide's image hint is tried first; a result must match the hint's subject words.
    The slide title is the fallback; its results must match the title AND mention the deck
    topic, because titles like 'Weight Updates' are ambiguous on their own. There is
    deliberately no topic-only fallback: a slide without a relevant match gets no image.
    """
    keywords = _keywords(title)
    candidates: list[tuple[str, str, str]] = []
    if hint:
        candidates += [(hint, hint, ""), (f"{hint} {topic}", hint, "")]
    if keywords:
        candidates += [(f"{keywords} {topic}", keywords, topic), (keywords, keywords, topic)]
    seen: list[tuple[str, str, str]] = []
    for query, focus, context in candidates:
        query = " ".join(query.split())
        if query and all(query != q for q, _, _ in seen):
            seen.append((query, focus, context))
    return seen


_used_lock = threading.Lock()


def _image_ext(data: bytes) -> str | None:
    """'png' or 'jpg' from the file's first bytes, or None for anything pdflatex cannot embed."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    return None


def _fetch_one(
    frame_number: int, hint: str, title: str, topic: str, used: set[str]
) -> tuple[str, bytes, str] | None:
    """Try specific queries in turn and download the best relevant image not already used.

    Returns (filename, bytes, credit)."""
    for query, focus, context in _queries(hint, title, topic):
        for found in find_images(query, focus, context):
            with _used_lock:
                if found.url in used:
                    continue
                used.add(found.url)
            data = download_image(found.url)
            ext = _image_ext(data) if data else None
            if ext:
                return f"img{frame_number}.{ext}", data, found.credit
    return None


def fetch_slide_images(latex: str, skip: set[int] | frozenset[int] = frozenset()) -> dict[str, bytes]:
    """Search and download images for every \\includegraphics{imgN} in the LaTeX (see fetch_slide_images_with_credits)."""
    return fetch_slide_images_with_credits(latex, skip)[0]


def fetch_slide_images_with_credits(
    latex: str, skip: set[int] | frozenset[int] = frozenset()
) -> tuple[dict[str, bytes], dict[str, str]]:
    """Search and download images for every \\includegraphics{imgN} in the LaTeX.

    Uses Wikimedia Commons and Openverse; no API key required.
    Returns ({'img2.jpg': bytes}, {'img2': 'credit line'}).
    Images are fetched in parallel for speed. Frame numbers in `skip` already have an image
    (for example a figure from the reference PDF) and are not searched.
    """
    refs = [n for n in image_references(latex) if n not in skip]
    if not refs:
        return {}, {}

    titles = extract_frame_titles(latex)
    hints = extract_image_hints(latex)
    topic = deck_topic(latex)

    tasks = [(n, hints.get(n, ""), titles.get(n, "")) for n in dict.fromkeys(refs)]
    images: dict[str, bytes] = {}
    credits: dict[str, str] = {}
    used: set[str] = set()
    with ThreadPoolExecutor(max_workers=min(len(tasks), 4)) as pool:
        futures = {pool.submit(_fetch_one, n, hint, title, topic, used): n for n, hint, title in tasks}
        for future in as_completed(futures):
            result = future.result()
            if result:
                name, data, credit = result
                images[name] = data
                credits[name.rsplit(".", 1)[0]] = credit
    return images, credits


SEARCH_PAGE_SIZE = 6


def search_images(query: str, topic: str = "", page: int = 1) -> list[dict]:
    """Images for the editor's per-slide search: up to SEARCH_PAGE_SIZE downloaded results.

    The person typed or confirmed the query, so any subject word in common is enough;
    the deck topic only orders the search, it is not required in each result.
    Returns [{'data': bytes, 'ext': 'jpg', 'credit': str, 'url': str}]."""
    query = " ".join(query.split())[:120]
    results = find_images(query, query, "", page=page, min_relevance=0.01)
    if len(results) < SEARCH_PAGE_SIZE and topic and page == 1:
        extra = find_images(f"{query} {_keywords(topic)}", query, "", page=1, min_relevance=0.01)
        known = {f.url for f in results}
        results += [f for f in extra if f.url not in known]
    chosen = results[: SEARCH_PAGE_SIZE * 2]  # some downloads fail; keep spares

    def fetch(found: Found) -> dict | None:
        data = download_image(found.url)
        ext = _image_ext(data) if data else None
        return {"data": data, "ext": ext, "credit": found.credit, "url": found.url} if ext else None

    with ThreadPoolExecutor(max_workers=6) as pool:
        downloaded = [item for item in pool.map(fetch, chosen) if item]
    return downloaded[:SEARCH_PAGE_SIZE]


def encode_images(images: dict[str, bytes]) -> dict[str, str]:
    """Base64-encode image bytes for JSON transport."""
    return {name: base64.b64encode(data).decode() for name, data in images.items()}


def decode_images(encoded: dict[str, str]) -> dict[str, bytes]:
    """Decode base64-encoded images back to bytes."""
    return {name: base64.b64decode(data) for name, data in encoded.items() if isinstance(data, str)}
