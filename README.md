# Python Beamer Deck Maker

A local web application that turns a topic, or your own PDF, into a LaTeX Beamer deck and a PowerPoint file, using Gemini, LaTeX and Poppler.

```
Presentation Brief ──▶ Gemini AI ──▶ Beamer LaTeX (.tex) ──▶ pdflatex / CLSI ──▶ PDF
                                                                                  │
Download (.pptx, .pdf, .tex) ◀── OpenXML PPTX Builder ◀── Poppler (pdftoppm) ◀────┘
```

- **Backend:** Python standard library only (`http.server`, `urllib`, `subprocess`, `zipfile`). No pip packages.
- **Frontend:** React, Tailwind CSS and JavaScript in `frontend/`, built with Vite. Node.js is needed to build it; once built, the Python server serves it and Node is not needed to run the app.

**Quick start:** see [Run on your machine](#run-on-your-machine). For normal use you start **one** server.

---

## Table of Contents

- [Python Beamer Deck Maker](#python-beamer-deck-maker)
  - [Table of Contents](#table-of-contents)
  - [How It Works](#how-it-works)
    - [Workflow Diagram](#workflow-diagram)
    - [Pipeline Breakdown](#pipeline-breakdown)
    - [How slides are stored: content, not LaTeX](#how-slides-are-stored-content-not-latex)
    - [Long topics and pasted text](#long-topics-and-pasted-text)
    - [Decks from your own PDF (RAG)](#decks-from-your-own-pdf-rag)
  - [Project Architecture \& Modular Structure](#project-architecture--modular-structure)
  - [Requirements \& Prerequisites](#requirements--prerequisites)
    - [Runtime Requirements](#runtime-requirements)
    - [System Binaries by Operating System](#system-binaries-by-operating-system)
      - [macOS](#macos)
      - [Ubuntu / Debian Linux](#ubuntu--debian-linux)
      - [Windows](#windows)
  - [Run on your machine](#run-on-your-machine)
    - [How many servers?](#how-many-servers)
    - [One-time setup](#one-time-setup)
    - [Option A: normal use (one server)](#option-a-normal-use-one-server)
    - [Option B: editing the frontend (two servers)](#option-b-editing-the-frontend-two-servers)
    - [Troubleshooting](#troubleshooting)
  - [Themes](#themes)
  - [Before going live](#before-going-live)
  - [Configuration](#configuration)
  - [HTTP API Reference](#http-api-reference)
    - [`GET /api/config`](#get-apiconfig)
    - [`POST /api/latex`](#post-apilatex)
    - [`POST /api/compile`](#post-apicompile)
    - [`POST /api/pptx`](#post-apipptx)
  - [Testing \& Verification](#testing--verification)
    - [End-to-End Workflow Verification](#end-to-end-workflow-verification)

---

## How It Works

### Workflow Diagram

```mermaid
flowchart TD
    User["User in Web Browser"] -->|"1. Submit Brief & Slide Count"| API_Latex["POST /api/latex"]
    API_Latex -->|"Prompt Engineering & Thought Filtering"| Gemini["Gemini API (generativelanguage.googleapis.com)"]
    Gemini -->|"Validates Frame Count & Document Structure"| API_Latex
    API_Latex -->|"Return Clean Beamer Source"| User
    
    User -->|"2. Compile Beamer Source"| API_Compile["POST /api/compile"]
    API_Compile --> LocalTex{"Local pdflatex available?"}
    LocalTex -->|"Yes (2 passes for references)"| SubprocessTeX["Local Subprocess (pdflatex)"]
    LocalTex -->|"No (fallback if configured)"| RemoteCLSI["Overleaf CLSI API"]
    SubprocessTeX -->|"Return Compiled PDF Bytes"| API_Compile
    RemoteCLSI -->|"Return Compiled PDF Bytes"| API_Compile
    API_Compile --> User
    
    User -->|"3. Request PPTX & Previews"| API_Pptx["POST /api/pptx"]
    API_Pptx --> Poppler["Poppler (pdftoppm -png -scale-to 1800)"]
    Poppler -->|"Rasterized Page PNGs"| PPTXBuilder["Pure-Python OpenXML Builder"]
    PPTXBuilder -->|"Assembles [Content_Types].xml, slides, relationships"| FinalPPTX["deck.pptx"]
    API_Pptx -->|"Base64 Data URIs & PPTX Binary"| User
    
    User -->|"Direct Download"| Download[".pptx / .pdf / .tex"]
```

### Pipeline Breakdown

1. **AI Generation (`deck_maker.generator`)** runs in two stages:
   - **Input**: a topic or brief (1–4,000 characters) and any slide count from 3 to 100 (`MAX_SLIDES` in `deck_maker/config.py`).
   - **Stage 1, topic analysis & planning (prompt engineering)**: Gemini analyses the raw topic, infers the audience, purpose and depth, and returns a JSON plan: a specific title and subtitle, a refined brief, and a slide-by-slide outline with 4–6 substantive key points, a layout (concept, process, comparison, example, data, case study, summary...) and an optional image phrase per slide. Decks of 6+ slides open with an agenda and every deck ends with concrete key takeaways. The plan is retried once if it has too few slides and trimmed (keeping the summary) if it has too many.
   - **Stage 2, writing**: the outline is written into Beamer frames in batches of 5, in parallel, so each call has room for detailed content (definitions, worked examples, booktabs tables, equations) and long decks never hit output-token limits. Each batch sees the whole outline, so slides stay coherent.
   - **Assembly & fitting**: frames are stitched under a fixed preamble with a generated title slide. Dense frames get a smaller font (inside each column for image layouts) plus Beamer's `shrink` option, so content never runs off the slide.
   - Filters out internal thought parts and Markdown fences, and retries transient provider errors (HTTP 429, 500, 502, 503, 504) with backoff.

2. **LaTeX Validation & Compilation (`deck_maker.compiler`)**:
   - When an image could not be found, its two-column layout is unwrapped so the text uses the full slide width.
   - Sanitizes and validates the incoming LaTeX source (enforcing document length <= 1 MB and required Beamer structure).
   - Executes `pdflatex` locally in an isolated temporary directory with `-no-shell-escape`, `-halt-on-error`, and `-interaction=nonstopmode`.
   - Runs **two compilation passes** so that Beamer page counters, navigation symbols, and cross-references resolve accurately.
   - If compilation fails, parses `main.log` to present a concise, actionable error excerpt back to the user.
   - Supports fallback compilation via a private Overleaf CLSI endpoint if local TeX is unavailable.

3. **PDF Rasterization & Preview Generation (`deck_maker.converter`)**:
   - Uses Poppler's `pdftoppm` utility to render each PDF page into high-resolution PNG images at up to 1,800 pixels on the longest side.
   - Converts each slide into a Base64 `data:image/png;base64,...` URI for instant slide-by-slide navigation in the browser.

4. **Pure-Python PowerPoint Assembly (`deck_maker.pptx_builder`)**:
   - Does **not** require `python-pptx` or any C-extension packages.
   - Builds a compliant ECMA-376 OpenXML PowerPoint (`.pptx`) ZIP package entirely in memory using Python's standard `zipfile` module.
   - Dynamically calculates slide dimensions in EMUs (English Metric Units) to prevent image distortion, perfectly centering slides across widescreen (16:9) and standard aspect ratios.

5. **Web interface (`frontend/`, served by `deck_maker.server`)**: a React app with separate pages.
   - **Create** (`/`): topic or brief, optional source material (a PDF or pasted text), slide count, pictures, optional title slide details (names, roll numbers, course, guide, department, institution, date) and a theme picker with sample slides for each theme.
   - **Edit** (`/edit`): the main editing screen. A slide list, a content editor for the selected slide and a preview of that slide side by side. You edit only words: titles, bullet and numbered lists with sub-points, paragraphs, definition/example/key-point boxes, tables, equations, pictures and the title slide. No LaTeX, packages or `\item` are shown. Use `**bold**` for emphasis and `$x^2$` for math. "Update slides" rebuilds the deck.
   - **LaTeX source (advanced)** (`/source`, linked from the Edit page): the generated Beamer LaTeX, for saving `.tex` or opening in Overleaf. Hand edits here replace the content until you discard them on the Edit page.
   - **Slides** (`/slides`): slide viewer (arrow keys work), PowerPoint and PDF downloads, and rebuilding after a theme change.
   - **Import PDF** (`/import`): convert any unencrypted PDF (up to 60 MB / 100 pages) to PowerPoint.
   - **Privacy policy** (`/privacy`) and **Terms and conditions** (`/terms`).

---

### When the AI is rate limited

Each AI call goes through a chain: `GEMINI_MODEL`, then Groq (if `GROQ_API_KEY` is set), then each model in `GEMINI_FALLBACK_MODELS`. A model that answers "rate limited" (HTTP 429, or Groq's 413 for a request above its per-minute token limit) is skipped for as long as it asked, so the other calls of the same deck go straight to the next model. An unavailable model (HTTP 404) is skipped for ten minutes and the next provider is tried. Busy errors (5xx) are retried twice before moving on. Real errors, such as a wrong Gemini key, are reported straight away.

For a live demonstration, test the configured models beforehand and keep a generated PDF, PowerPoint and Beamer project as a backup. Editing an existing deck, rebuilding it, and importing a PDF do not require AI generation calls. Adding `GROQ_API_KEY` provides a separate provider, but every provider still has its own limits. Short cooldowns help with per-minute limits; daily quotas require a quota reset or an increase. Alternative Gemini models may have different pricing and availability; consult your account's active limits.

Math in slides is only typeset when it uses standard amsmath/amssymb commands; anything else (for example `\SI`, `\degree`) is shown as text, so one unusual formula can never stop a deck from compiling.

### How slides are stored: content, not LaTeX

The model writes each slide as structured content (JSON), never as raw LaTeX:

```json
{"title": "...", "subtitle": "...",
 "titlePage": {"presenters": "Name (Roll No.)\nName", "course": "", "guide": "", "department": "", "institution": "", "date": "", "basedOn": ""},
 "slides": [{"title": "...", "blocks": [
   {"type": "bullets", "items": [{"text": "**Key** term with $x^2$", "children": ["sub-point"]}]},
   {"type": "numbered", "items": [...]}, {"type": "text", "text": "..."},
   {"type": "box", "style": "definition|example|alert", "title": "", "text": "..."},
   {"type": "table", "header": ["A", "B"], "rows": [["1", "2"]]},
   {"type": "equation", "latex": "E = mc^2"}],
   "image": {"name": "img3", "query": "..."}, "source": "pp. 3-5"}]}
```

`deck_maker/content.py` is the only place LaTeX is produced. It cleans this content, escapes all text, blocks unsafe TeX commands inside math, and renders the Beamer document. So the Edit page, the API and the model all work with the same simple shape, and a typo can no longer break the LaTeX. `POST /api/render` with `{"content": ...}` returns `{"latex", "content"}`; `POST /api/latex` now returns `content` too and accepts `sourceText` and `titlePage`.

Title slide details are placed on the title slide as typed and are never sent to the model.

### Long topics and pasted text

Choose **Paste text** as source material to build a deck from notes, an article or a chapter (up to 1,000,000 characters). Short text is given to the model whole. Text too long for the model's context window goes through the same RAG pipeline as PDFs (chunking, BM25, optional embeddings), so only the passages that match each slide are sent.

### Decks from your own PDF (RAG)

Attach a **Reference PDF** next to the topic and the deck is built only from that document:

```
PDF ──▶ pdftotext (page by page) ──▶ page-aware chunks (p12_c3) ──▶ BM25 + Gemini embeddings
                                                                          │
slides with "Source: pp. 12–13" ◀── writer (per-slide excerpts) ◀── planner (topic passages) ◀── hybrid search + RRF
```

1. **Extract**: Poppler's `pdftotext` reads each page separately, so every chunk knows its page.
2. **Chunk**: a recursive splitter (paragraph → line → sentence → word), 1,200 characters with 200 overlap. Chunks never cross pages; ids look like `p12_c3`.
3. **Index**: a pure-Python BM25 index plus Gemini embeddings (`gemini-embedding-001`, 768 dims), kept in memory. If embeddings fail, search uses BM25 only. The last 4 documents are cached by content hash, so regenerating doesn't re-embed.
4. **Retrieve for planning**: short documents go to the planner whole. Longer ones are searched for the topic with hybrid search, fused with Reciprocal Rank Fusion, and the passages are passed back in document order.
5. **Plan**: the planner may only use those passages. Each slide lists the chunk ids it relies on, and ids the model invented are removed. If the document doesn't cover the topic, the request fails with HTTP 422 instead of producing an unsupported deck.
6. **Write**: each slide gets a fresh search on its own title and key points, combined with the planner's cited chunks. The writer uses only these excerpts, and a `Source: pp. …` footer is added in code.
7. **Figures** (when *Include images* is on): Poppler's `pdfimages` lists the PDF's embedded images. Masks, icons smaller than 150 px, banners wider than 5:1, and logos repeated on 3 or more pages are skipped. Each kept figure is paired with its caption ("Figure 2.1: …") from the page text. The planner sees the list and assigns a figure to a slide where it helps, each figure at most once. Those slides use the original figure, and its page is added to the footer. Slides without a matching figure fall back to Wikimedia search.

   Limitation: only embedded raster images are found. Diagrams drawn as vector graphics in the PDF are not extracted.

The package is `deck_maker/rag/`. It is adapted from the QueryDocAI pipeline, with Qdrant, sentence-transformers, PyMuPDF and LangChain replaced so the app still needs no pip packages.

## Project Architecture & Modular Structure

The project is structured into a clean, decoupled Python package (`deck_maker`), fronted by an entry-point script (`app.py`):

```
deck/
├── app.py                      # Main entrypoint CLI and backwards-compatible facade
├── requirements.txt            # Python & system dependency documentation
├── README.md                   # Comprehensive documentation
├── .env.example                # Template for environment configuration
├── .env                        # Local configuration (API keys, ports, paths)
│
├── deck_maker/                 # Core modular package
│   ├── __init__.py             # Exports public API
│   ├── __main__.py             # CLI runner: python -m deck_maker
│   ├── config.py               # Settings, environment loader & tool auto-discovery
│   ├── exceptions.py           # Domain exceptions (AppError)
│   ├── generator.py            # Gemini AI Beamer generation & frame retry logic
│   ├── compiler.py             # LaTeX validation, pdflatex subprocess & CLSI
│   ├── pptx_builder.py         # Pure-Python OpenXML PPTX generation from PNGs
│   ├── converter.py            # Poppler rasterization & preview conversion
│   ├── rag/                    # Retrieval over a reference PDF
│   │   ├── __init__.py         # build_index() + per-document cache
│   │   ├── extract.py          # PDF -> pages (pdftotext)
│   │   ├── chunker.py          # Recursive, page-aware chunking
│   │   ├── bm25.py             # Pure-Python Okapi BM25
│   │   ├── embeddings.py       # Gemini embedding API (optional dense vectors)
│   │   ├── figures.py          # Embedded figures + captions (pdfimages)
│   │   ├── retriever.py        # DocumentIndex: hybrid search + RRF
│   │   └── grounding.py        # Context formatting, citation checks, page labels
│   └── server.py               # HTTP request routing, security headers & concurrency locks
│
├── frontend/                   # React + Tailwind web app (Vite)
│   ├── index.html              # HTML shell, favicon links
│   ├── vite.config.js          # Dev server proxy to the Python API, build settings
│   ├── public/
│   │   ├── sample-deck.json    # Example deck in the content format ("Open the example deck")
│   │   ├── sample.tex          # Small Beamer fixture used by tests
│   │   ├── favicon.svg, favicon-32.png, apple-touch-icon.png
│   │   └── theme-previews/     # Rendered sample slides for each theme
│   ├── src/
│   │   ├── main.jsx, App.jsx   # Entry point and routes
│   │   ├── site.js             # Site name, domain, operator, contact email
│   │   ├── state/DeckContext.jsx  # Shared state and API calls
│   │   ├── lib/                # API helpers, themes, applyTheme.js, deckContent.js (+ tests)
│   │   ├── components/         # Layout, theme picker, status bar, legal page parts
│   │   │   └── editor/         # Slide, block, title slide editors and the slide preview
│   │   └── pages/              # Create, Edit, Source, Slides, Import, Privacy, Terms, 404
│   ├── scripts/
│   │   ├── check-copy.mjs      # Fails the build on banned copy/styles (runs before build)
│   │   └── launch-check.mjs    # Pre-launch checklist
│   └── dist/                   # Built app served by Python (generated, not committed)
│
├── scripts/
│   └── render_theme_previews.py  # Regenerates frontend/public/theme-previews/
│
└── tests/                      # Modular unit test suite
    ├── __init__.py
    ├── test_config.py          # Configuration and path resolution tests
    ├── test_compiler.py        # LaTeX sanitization and error log parsing tests
    ├── test_generator.py       # Prompt validation and frame count retry tests
    ├── test_pptx.py            # OpenXML PPTX structure and dimension tests
    ├── test_converter.py       # PDF validation tests
    ├── test_rag.py             # Extraction, chunking, retrieval and grounded generation tests
    ├── test_content.py         # Content model, escaping, unsafe math, /api/render, pasted text
    └── test_server.py          # HTTP routing and security tests
```

---

## Requirements & Prerequisites

### Runtime Requirements
- **Python 3.10 or newer.** No pip packages: the backend uses only the standard library.
- **Node.js 20.19 or newer (or 22.12+)** with npm, to install and build the frontend. Check with `node -v`.

### System Binaries by Operating System

To compile LaTeX and render previews to PowerPoint, install `pdflatex` and Poppler. Poppler also provides `pdftotext` and `pdfimages`, used for reference PDFs and their figures.

#### macOS
```bash
# TeX distribution (pdflatex)
brew install --cask mactex-no-gui
# Alternatively, for a lighter install:
# brew install basictex && sudo tlmgr install beamer

# Poppler (pdftoppm)
brew install poppler
```

#### Ubuntu / Debian Linux
```bash
sudo apt update
sudo apt install -y texlive-latex-recommended texlive-latex-extra poppler-utils
```

#### Windows
1. **LaTeX (MiKTeX)**: Install via [miktex.org](https://miktex.org) or via winget:
   ```powershell
   winget install MiKTeX.MiKTeX
   ```
   *(Ensure "Always install missing packages on the fly" is enabled in MiKTeX settings).*
2. **Poppler**: Install via Scoop (`scoop install poppler`) or Chocolatey (`choco install poppler`), or extract a binary release and set `PDFTOPPM_PATH` in `.env`.

---

## Run on your machine

### How many servers?

| What you want | Servers to start | Open |
|---|---|---|
| **Use the app** | **1**: `python app.py` (serves the built frontend and the API) | http://127.0.0.1:3000 |
| **Change the React code** with live reload | **2**: `python app.py` (API) **and** `npm run dev` (frontend) | http://127.0.0.1:5173 |

Nothing else is needed: no database, no Docker and no separate RAG or vector server. PDF search runs inside the Python server.

### One-time setup

1. **Install the tools** for your OS (see [System Binaries](#system-binaries-by-operating-system)), plus Python 3.10+ and Node.js 20.19+.

2. **Create your `.env`** in the project root and add your Gemini API key:
   ```bash
   cd deck
   cp .env.example .env
   ```
   ```dotenv
   GEMINI_API_KEY=your_gemini_api_key_here
   ```
   Without a key the app still runs: you can open the example deck, edit it, build it and convert PDFs. Only generating decks needs the key.

3. **Check that the tools are found**:
   ```bash
   python app.py --check
   ```
   `generate`, `compile`, `render` and `sourcePdf` should all be `true`.

4. **Install the frontend packages** (once, and again whenever `frontend/package.json` changes):
   ```bash
   cd frontend
   npm install
   cd ..
   ```

### Option A: normal use (one server)

```bash
# 1. Build the frontend (repeat whenever files in frontend/ change)
cd frontend
npm run build
cd ..

# 2. Start the app
python app.py
```

Open **http://127.0.0.1:3000**. Stop the server with `Ctrl+C`.

To use another port, run `python app.py --port 3100` or set `PORT=3100` in `.env`.

### Option B: editing the frontend (two servers)

Open two terminal windows in the project folder.

**Terminal 1, the API:**
```bash
python app.py
```

**Terminal 2, the frontend with live reload:**
```bash
cd frontend
npm run dev
```

Open **http://127.0.0.1:5173** (the address Vite prints). Changes in `frontend/src` show up immediately. Vite forwards every `/api/...` request to the Python server on port 3000.

If the API runs on a port other than 3000, change `backend` at the top of `frontend/vite.config.js` to match.

When you finish, run `npm run build` so that Option A serves your changes.

### Troubleshooting

| Message or symptom | Fix |
|---|---|
| `python: command not found` | Use `python3` instead of `python` in every command. |
| `The frontend is not built` on port 3000 | Run `cd frontend && npm install && npm run build`, then reload the page. |
| `Could not start on port 3000` | Another program is using the port. Run `python app.py --port 3100`, or find the program with `lsof -iTCP:3000 -sTCP:LISTEN`. |
| Old UI after editing React code | Option A serves `frontend/dist`. Run `npm run build` again. |
| API errors or `ECONNREFUSED` in Option B | The Python server in Terminal 1 is not running, or not on port 3000. |
| Generate button is disabled | `GEMINI_API_KEY` is missing from `.env`. Add it and restart `python app.py`. |
| No slide preview on the Edit page, or no "Build slides" button on the LaTeX source page | No LaTeX compiler was found. Install one, or use "Open in Overleaf". |
| `Copy check failed` during `npm run build` | The file and line shown contain a banned pattern (em dash, emoji, gradient, pill button and so on). Change that line. |

---

## Themes

Six themes are available: Classic, Teal, Crimson, Academic, Minimal and Dark. They are defined in `frontend/src/lib/themes.json` and use only themes that ship with Beamer, so they also work in Overleaf. Choosing a theme rewrites only a marked block at the top of the LaTeX source (`% deck-theme:start` to `% deck-theme:end`). It works for generated, pasted and example decks, and slide content is never changed.

After editing `themes.json`, regenerate the preview images:

```bash
python scripts/render_theme_previews.py
```

---

## Before going live

Do not publish the site until every item passes:

```bash
cd frontend
npm run launch-check
```

It checks that `frontend/src/site.js` has your **custom domain**, **operator name** and **contact email**, that the **favicon** is present and linked, that the **privacy policy** and **terms** pages exist, and that there is no "made with" tag. The privacy policy and terms describe what this code does; have them reviewed for your country before launch.

The Python server is built for local use: it listens only on `127.0.0.1` and compiles one deck at a time. Hosting it publicly needs a reverse proxy with HTTPS (for example Caddy or nginx) in front of it.

---

## Configuration

| Environment Variable | Default | Description |
|---|---|---|
| `PORT` | `3000` | Local HTTP port to bind to (localhost only). |
| `GEMINI_API_KEY` | *(empty)* | Google Gemini API key. Required only for AI slide generation. |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Gemini model identifier used for Beamer generation. |
| `GROQ_API_KEY` | (empty) | Optional. Groq is used when the main Gemini model is rate limited or busy. |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Groq model used as the first fallback. |
| `GEMINI_FALLBACK_MODELS` | `gemini-3.5-flash,gemini-3.1-flash-lite` | Alternate Gemini models tried after Groq; availability, quotas and pricing depend on the model and account. |
| `LATEX_COMMAND` | `pdflatex` | Executable name or full path to `pdflatex`. Automatically discovers macOS, Linux, and Windows paths if unset. |
| `LATEX_TIMEOUT_MS` | `180000` | Timeout budget for both compilation passes in milliseconds (10,000–600,000). |
| `PDFTOPPM_PATH` | *(empty)* | Full path to `pdftoppm` binary, or blank for automatic PATH and system discovery. |
| `PDFTOTEXT_PATH` | *(empty)* | Full path to Poppler `pdftotext`, used to read reference PDFs. Auto-discovered if unset. |
| `PDFIMAGES_PATH` | *(empty)* | Full path to Poppler `pdfimages`, used to reuse a reference PDF's figures on slides. Auto-discovered if unset. |
| `GEMINI_EMBED_MODEL` | `gemini-embedding-001` | Embedding model for reference-PDF search. |
| `RAG_DENSE` | `1` | Set to `0` to search reference PDFs with BM25 only (no embedding calls). |
| `OVERLEAF_CLSI_URL`| *(empty)* | Optional private Overleaf CLSI compilation service URL (used when no local compiler exists). |

---

## HTTP API Reference

The service binds exclusively to `127.0.0.1` and enforces strict security headers (`Content-Security-Policy`, `Cache-Control: no-store`, and cross-origin POST blocking).

### `GET /api/config`
Returns system status and capabilities without exposing sensitive credentials.
- **Response `200 OK`**:
  ```json
  {
    "generate": true,
    "compile": true,
    "render": true,
    "model": "gemini-3.5-flash-lite",
    "compiler": "/usr/bin/pdflatex",
    "renderer": "/usr/bin/pdftoppm",
    "clsi": false
  }
  ```

### `POST /api/latex`
Generates Beamer LaTeX from a text brief.
- **Request Headers**: `Content-Type: application/json`
- **Request Body**:
  ```json
  {
    "brief": "Explain the water cycle to middle school students.",
    "slideCount": 4,
    "sourcePdf": "<optional base64 PDF, up to 30 MB>",
    "sourceName": "chapter4.pdf"
  }
  ```
  With `sourcePdf`, the deck is grounded in that document (see *Decks from your own PDF*). It returns `422` if the PDF has no selectable text or doesn't cover the topic.
- **Response `200 OK`**:
  ```json
  {
    "latex": "\\documentclass[aspectratio=169]{beamer}..."
  }
  ```

### `POST /api/compile`
Compiles Beamer LaTeX source code into a PDF.
- **Request Headers**: `Content-Type: application/json`
- **Request Body**:
  ```json
  {
    "latex": "\\documentclass[aspectratio=169]{beamer}\\begin{document}\\begin{frame}{Title}\\end{frame}\\end{document}"
  }
  ```
- **Response `200 OK`**: Raw PDF bytes (`Content-Type: application/pdf`).
- **Response `422 Unprocessable Entity`**: Compilation failure with compiler log excerpt.
- **Response `429 Too Many Requests`**: Another compilation is currently running.

### `POST /api/pptx`
Renders a PDF into slide images and generates a PowerPoint presentation.
- **Request Headers**: `Content-Type: application/pdf`
- **Request Body**: Raw PDF bytes (up to 60 MB, max 100 pages).
- **Responses**:
  - When header `Accept: application/json` is sent:
    ```json
    {
      "slides": [
        "data:image/png;base64,iVBORw0KGgo...",
        "data:image/png;base64,iVBORw0KGgo..."
      ],
      "pptx": "UEsDBBQAAAAIA..."
    }
    ```
  - Default / binary download:
    Returns raw `.pptx` bytes with header `Content-Disposition: attachment; filename="deck.pptx"`.

---

## Testing & Verification

Run the comprehensive unit test suite:

```bash
# Backend unit tests
python -m unittest discover -s tests -v

# Legacy regression suite
python test_app.py

# Frontend tests (theme handling)
cd frontend && npm test
```

Server tests that load the web app are skipped until the frontend has been built.

### End-to-End Workflow Verification
The included `verify_workflow.py` script validates the end-to-end HTTP pipeline by starting an ephemeral in-process server, testing compilation, preview extraction, and OpenXML relationship integrity:

```bash
# Verify using local sample template
python verify_workflow.py

# Verify using live Gemini API call
python verify_workflow.py --gemini
```
Artifacts from verification tests are saved into `output/sample/` or `output/gemini/` (ignored by git).
