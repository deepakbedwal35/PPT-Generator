import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { base64ToBlob, fileToBase64, MAX_PDF, MB, postJson, PPTX_TYPE, request } from '../lib/api.js';
import { applyTheme } from '../lib/applyTheme.js';
import { nextImageName, usedImages } from '../lib/deckContent.js';
import { clearDraft, clearSaved, loadSaved, save } from '../lib/storage.js';
import { defaultThemeId, getTheme } from '../lib/themes.js';

const DeckContext = createContext(null);

// builtFrom: the LaTeX the slides were built from. builtContent: the content behind that LaTeX, or null
// when the LaTeX was written by hand. The Edit page uses it to match previews to slides.
// pdf and pptx keep the files themselves, so they can be saved in the browser and restored after a refresh.
const EMPTY_DECK = { slides: [], pptxUrl: '', pdfUrl: '', pdf: null, pptx: null, builtFrom: null, builtContent: null };

// The deck lives as editable content (see deck_maker/content.py). LaTeX is rendered from it by the
// server. `latexMode` is 'custom' only after someone edits the LaTeX by hand on the advanced page.
export function DeckProvider({ children }) {
  const [config, setConfig] = useState(null);
  const [configError, setConfigError] = useState('');
  const [content, setContent] = useState(null);
  const [appliedKey, setAppliedKey] = useState('');
  const [latex, setLatex] = useState('');
  const [latexMode, setLatexMode] = useState('content');
  const [images, setImages] = useState({});
  const [themeId, setThemeId] = useState(defaultThemeId);
  const [deck, setDeck] = useState(EMPTY_DECK);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState({ message: '', error: false });
  const [restored, setRestored] = useState(false);
  // How the current deck was generated: the step-by-step Markdown log and, if the AI rate limit cut
  // generation short, the warning saying which slides were made. Null for decks not generated here.
  const [generation, setGeneration] = useState(null);
  const busyRef = useRef(false);
  const themeRef = useRef(themeId);
  themeRef.current = themeId;

  useEffect(() => {
    request('/api/config')
      .then(response => response.json())
      .then(setConfig)
      .catch(error => setConfigError(error.message));
  }, []);

  // Bring back the deck from the last visit (content, pictures, previews and built files).
  useEffect(() => {
    let cancelled = false;
    loadSaved().then(saved => {
      if (cancelled) return;
      if (saved) {
        setContent(saved.content ?? null);
        setAppliedKey(saved.appliedKey ?? '');
        setLatex(saved.latex ?? '');
        setLatexMode(saved.latexMode ?? 'content');
        setImages(saved.images ?? {});
        if (saved.themeId) setThemeId(saved.themeId);
        setGeneration(saved.generation ?? null);
        const built = saved.deck;
        if (built?.slides?.length && built.pdf && built.pptx) {
          setDeck({
            ...EMPTY_DECK,
            ...built,
            pdfUrl: URL.createObjectURL(built.pdf),
            pptxUrl: URL.createObjectURL(built.pptx),
          });
        }
      }
      setRestored(true);
    });
    return () => { cancelled = true; };
  }, []);

  // Save after every change, once the saved deck has been loaded (so it is never overwritten by the empty start).
  useEffect(() => {
    if (!restored) return undefined;
    const timer = setTimeout(() => {
      const { pdfUrl, pptxUrl, ...built } = deck;
      save({ content, appliedKey, latex, latexMode, images, themeId, deck: built, generation });
    }, 400);
    return () => clearTimeout(timer);
  }, [restored, content, appliedKey, latex, latexMode, images, themeId, deck, generation]);

  // Object URLs hold the PPTX and PDF in memory; release them when a deck is replaced.
  useEffect(() => () => {
    if (deck.pptxUrl) URL.revokeObjectURL(deck.pptxUrl);
    if (deck.pdfUrl) URL.revokeObjectURL(deck.pdfUrl);
  }, [deck]);

  const report = useCallback((message, error = false) => setStatus({ message, error }), []);

  const work = useCallback(async (message, action) => {
    if (busyRef.current) return false;
    busyRef.current = true;
    setBusy(true);
    report(message);
    try {
      await action();
      return true;
    } catch (error) {
      report(error.message, true);
      return false;
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }, [report]);

  const buildPowerPoint = useCallback(async (pdf, builtFrom, builtContent = null) => {
    if (pdf.size > MAX_PDF) throw new Error(`PDF files must be ${MAX_PDF / MB} MB or smaller.`);
    report('Rendering slides and building the PowerPoint file...');
    const response = await request('/api/pptx', {
      method: 'POST',
      headers: { 'Content-Type': 'application/pdf', Accept: 'application/json' },
      body: pdf,
    });
    const result = await response.json();
    const pptx = base64ToBlob(result.pptx, PPTX_TYPE);
    setDeck({
      slides: result.slides,
      pdf,
      pptx,
      pdfUrl: URL.createObjectURL(pdf),
      pptxUrl: URL.createObjectURL(pptx),
      builtFrom,
      builtContent,
    });
    const count = result.slides.length;
    report(`${count} ${count === 1 ? 'slide is' : 'slides are'} ready.`);
  }, [report]);

  const compileSource = useCallback(async (source, sourceImages, builtContent = null) => {
    report('Building the slides...');
    const body = { latex: source };
    if (Object.keys(sourceImages).length) body.images = sourceImages;
    const response = await postJson('/api/compile', body);
    await buildPowerPoint(await response.blob(), source, builtContent);
  }, [buildPowerPoint, report]);

  // Render content to LaTeX on the server, apply the theme and, when a compiler exists, build.
  const renderAndBuild = useCallback(async (nextContent, allImages) => {
    const result = await (await postJson('/api/render', { content: nextContent })).json();
    const themed = applyTheme(result.latex, getTheme(themeRef.current));
    // Pictures that were replaced or removed are dropped, so they are not sent to the compiler again.
    const nextImages = usedImages(result.content, allImages);
    setImages(nextImages);
    setContent(result.content);
    setAppliedKey(JSON.stringify(result.content));
    setLatex(themed);
    setLatexMode('content');
    if (config?.compile) await compileSource(themed, nextImages, result.content);
    else report('Content updated. Install a LaTeX compiler on the server to see the slides here.');
  }, [compileSource, config, report]);

  const generate = useCallback(({ brief, includeImages, sourceFile, sourceText, titlePage }) => {
    const from = sourceFile ? `Reading ${sourceFile.name}, finding the topic and planning`
      : sourceText ? 'Reading your text, finding the topic and planning'
        : 'Planning';
    return work(`${from} the slides, then writing the content${includeImages ? ' and finding images' : ''}...`, async () => {
      const body = { brief, includeImages, titlePage };
      if (sourceFile) {
        body.sourcePdf = await fileToBase64(sourceFile);
        body.sourceName = sourceFile.name;
      }
      if (sourceText) body.sourceText = sourceText;
      let response;
      try {
        response = await postJson('/api/latex', body);
      } catch (error) {
        if (error.code !== 'off_topic') throw error;
        const source = sourceFile ? `"${sourceFile.name}"` : 'your pasted text';
        const goOn = window.confirm(
          `${error.message}\n\nThe topic "${brief.trim().slice(0, 80)}" is not covered in ${source}. `
          + 'Make the deck anyway from general knowledge (not from your document)?',
        );
        if (!goOn) throw new Error('Stopped: the topic is not in your source material. Change the topic or the document.');
        report('Planning the slides from general knowledge, then writing the content...');
        // The document is not used now, so it is not uploaded again.
        response = await postJson('/api/latex', { brief, includeImages, titlePage, allowOffTopic: true });
      }
      const result = await response.json();
      const themed = applyTheme(result.latex, getTheme(themeRef.current));
      const generatedImages = result.images || {};
      setContent(result.content);
      setAppliedKey(JSON.stringify(result.content));
      setLatex(themed);
      setLatexMode('content');
      setImages(generatedImages);
      setDeck(EMPTY_DECK);
      setGeneration({
        trace: result.trace || '',
        traceFile: result.traceFile || 'generation-log.md',
        warning: result.warning || '',
      });
      if (config?.compile) await compileSource(themed, generatedImages, result.content);
      else report('The deck is ready to edit. Install a LaTeX compiler on the server to see the slides here.');
      // A deck cut short by the rate limit is still shown; the status line says what is missing.
      if (result.warning) report(result.warning, true);
    });
  }, [compileSource, config, report, work]);

  const applyContent = useCallback(
    () => work('Updating the slides...', () => renderAndBuild(content, images)),
    [content, images, renderAndBuild, work],
  );

  const loadExample = useCallback(() => work('Loading the example deck...', async () => {
    const example = await (await request('/sample-deck.json')).json();
    setImages({});
    setGeneration(null);
    setDeck(EMPTY_DECK);
    await renderAndBuild(example, {});
  }), [renderAndBuild, work]);

  const chooseTheme = useCallback(id => {
    setThemeId(id);
    setLatex(current => (current.trim() ? applyTheme(current, getTheme(id)) : current));
  }, []);

  // Advanced page: hand-edited LaTeX replaces the content until the user goes back to content.
  const editLatex = useCallback(value => {
    setLatex(value);
    setLatexMode(content ? 'custom' : 'content');
    setStatus({ message: '', error: false });
  }, [content]);

  const discardLatexEdits = useCallback(
    () => work('Restoring the slides from your content...', () => renderAndBuild(content, images)),
    [content, images, renderAndBuild, work],
  );

  const compile = useCallback(
    () => work('Preparing the slides...', () => compileSource(latex, images)),
    [compileSource, images, latex, work],
  );

  const importPdf = useCallback(
    file => work(`Importing ${file.name}...`, () => buildPowerPoint(file, null)),
    [buildPowerPoint, work],
  );

  // Put a picture (uploaded, found or drawn) on a slide. Each new picture gets a new name, so the
  // slide's content changes and the editor knows the slides need updating.
  const setSlideImage = useCallback((slideIndex, { image, ext, credit = '', query = '' }) => {
    const name = nextImageName(content, images);
    setImages(current => ({ ...current, [`${name}.${ext}`]: image }));
    setContent(current => ({
      ...current,
      slides: current.slides.map((slide, i) => (i === slideIndex ? { ...slide, image: { name, query, credit } } : slide)),
    }));
  }, [content, images]);

  // Forget the current deck, here and in the browser's storage.
  const startOver = useCallback(() => {
    if (busyRef.current) return;
    setContent(null);
    setAppliedKey('');
    setLatex('');
    setLatexMode('content');
    setImages({});
    setDeck(EMPTY_DECK);
    setGeneration(null);
    setStatus({ message: '', error: false });
    clearSaved();
    clearDraft();
  }, []);

  const dirty = content !== null && JSON.stringify(content) !== appliedKey;
  // A deck built from LaTeX is out of date once that LaTeX changes (for example a new theme).
  const outdated = deck.builtFrom !== null && deck.slides.length > 0 && deck.builtFrom !== latex;

  const value = useMemo(() => ({
    config, configError, content, setContent, dirty, latex, latexMode, images, themeId, deck, busy, status,
    generation, restored, startOver, outdated, generate, applyContent, loadExample, chooseTheme, editLatex, discardLatexEdits, compile,
    importPdf, report, setSlideImage,
  }), [config, configError, content, dirty, latex, latexMode, images, themeId, deck, busy, status, generation, restored,
    startOver, outdated,
    generate, applyContent, loadExample, chooseTheme, editLatex, discardLatexEdits, compile, importPdf, report,
    setSlideImage]);

  return <DeckContext.Provider value={value}>{children}</DeckContext.Provider>;
}

export function useDeck() {
  const context = useContext(DeckContext);
  if (!context) throw new Error('useDeck must be used inside DeckProvider.');
  return context;
}
