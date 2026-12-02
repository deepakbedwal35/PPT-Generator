"""Image search and download using Wikimedia Commons (no API key required)."""

from __future__ import annotations

import base64
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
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
        "iiextmetadatafilter": "Categories|ImageDescription|ObjectName|Restrictions",
        "iiurlwidth": "800",
        "format": "json",
        "gsrlimit": "15",
    })
    request = urllib.request.Request(
        f"https://commons.wikimedia.org/w/api.php?{params}",
        headers={"User-Agent": _USER_AGENT},
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            data = json.load(response)
        pages = data.get("query", {}).get("pages", {})
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, KeyError):
        return []
    threshold = _min_relevance(focus)
    context_words = _subject_words(context)
    scored: list[tuple[float, int, str]] = []
    for page in pages.values():
        info = (page.get("imageinfo") or [{}])[0]
        thumb = info.get("thumburl")
        if not thumb or info.get("mime", "") not in _IMAGE_MIMES or not _is_safe_page(page):
            continue
        words = _page_words(page)
        if context_words and not context_words & words:
            continue
        score = _relevance(words, focus)
        if score >= threshold:
            scored.append((-score, page.get("index", 999), thumb))
    return [thumb for _, _, thumb in sorted(scored)]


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


def _fetch_one(
    frame_number: int, hint: str, title: str, topic: str, used: set[str]
) -> tuple[str, bytes] | None:
    """Try specific queries in turn and download the best relevant image not already used."""
    for query, focus, context in _queries(hint, title, topic):
        for url in search_candidates(query, focus, context):
            with _used_lock:
                if url in used:
                    continue
                used.add(url)
            data = download_image(url)
            if data:
                ext = "png" if url.lower().split("?")[0].endswith(".png") else "jpg"
                return f"img{frame_number}.{ext}", data
    return None


def fetch_slide_images(latex: str, skip: set[int] | frozenset[int] = frozenset()) -> dict[str, bytes]:
    """Search and download images for every \\includegraphics{imgN} in the LaTeX.

    Uses Wikimedia Commons — no API key required.
    Returns a dict mapping filenames (e.g. 'img2.jpg') to image bytes.
    Images are fetched in parallel for speed. Frame numbers in `skip` already have an image
    (for example a figure from the reference PDF) and are not searched.
    """
    refs = [n for n in image_references(latex) if n not in skip]
    if not refs:
        return {}

    titles = extract_frame_titles(latex)
    hints = extract_image_hints(latex)
    topic = deck_topic(latex)

    tasks = [(n, hints.get(n, ""), titles.get(n, "")) for n in dict.fromkeys(refs)]
    images: dict[str, bytes] = {}
    used: set[str] = set()
    with ThreadPoolExecutor(max_workers=min(len(tasks), 4)) as pool:
        futures = {pool.submit(_fetch_one, n, hint, title, topic, used): n for n, hint, title in tasks}
        for future in as_completed(futures):
            result = future.result()
            if result:
                images[result[0]] = result[1]

    return images


def encode_images(images: dict[str, bytes]) -> dict[str, str]:
    """Base64-encode image bytes for JSON transport."""
    return {name: base64.b64encode(data).decode() for name, data in images.items()}


def decode_images(encoded: dict[str, str]) -> dict[str, bytes]:
    """Decode base64-encoded images back to bytes."""
    return {name: base64.b64decode(data) for name, data in encoded.items()}
