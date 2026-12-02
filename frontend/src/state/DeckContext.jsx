import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { base64ToBlob, fileToBase64, MAX_PDF, MB, postJson, PPTX_TYPE, request } from '../lib/api.js';
import { applyTheme } from '../lib/applyTheme.js';
import { defaultThemeId, getTheme } from '../lib/themes.js';

const DeckContext = createContext(null);

const EMPTY_DECK = { slides: [], pptxUrl: '', pdfUrl: '', builtFrom: null };

export function DeckProvider({ children }) {
  const [config, setConfig] = useState(null);
  const [configError, setConfigError] = useState('');
  const [latex, setLatexState] = useState('');
  const [images, setImages] = useState({});
  const [themeId, setThemeId] = useState(defaultThemeId);
  const [deck, setDeckState] = useState(EMPTY_DECK);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState({ message: '', error: false });
  const busyRef = useRef(false);
  const themeRef = useRef(themeId);
  themeRef.current = themeId;

  useEffect(() => {
    request('/api/config')
      .then(response => response.json())
      .then(setConfig)
      .catch(error => setConfigError(error.message));
  }, []);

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

  const buildPowerPoint = useCallback(async (pdf, builtFrom) => {
    if (pdf.size > MAX_PDF) throw new Error(`PDF files must be ${MAX_PDF / MB} MB or smaller.`);
    report('Rendering slides and building the PowerPoint file...');
    const response = await request('/api/pptx', {
      method: 'POST',
      headers: { 'Content-Type': 'application/pdf', Accept: 'application/json' },
      body: pdf,
    });
    const result = await response.json();
    const pptxUrl = URL.createObjectURL(base64ToBlob(result.pptx, PPTX_TYPE));
    setDeckState({ slides: result.slides, pptxUrl, pdfUrl: URL.createObjectURL(pdf), builtFrom });
    const count = result.slides.length;
    report(`${count} ${count === 1 ? 'slide is' : 'slides are'} ready to download.`);
  }, [report]);

  const compileSource = useCallback(async (source, sourceImages) => {
    report('Compiling the Beamer source...');
    const body = { latex: source };
    if (Object.keys(sourceImages).length) body.images = sourceImages;
    const response = await postJson('/api/compile', body);
    await buildPowerPoint(await response.blob(), source);
  }, [buildPowerPoint, report]);

  // Text typed by the user. Downloaded slide images are tied to the generated source, so they
  // are dropped on manual edits, as in the original app.
  const editLatex = useCallback(value => {
    setLatexState(value);
    setImages({});
    setStatus({ message: '', error: false });
  }, []);

  const chooseTheme = useCallback(id => {
    setThemeId(id);
    setLatexState(current => (current.trim() ? applyTheme(current, getTheme(id)) : current));
  }, []);

  const generate = useCallback(({ brief, slideCount, includeImages, sourceFile }) => {
    const plan = sourceFile
      ? `Reading ${sourceFile.name}, finding the topic and planning ${slideCount} slides`
      : `Planning ${slideCount} slides`;
    const extra = slideCount > 20 ? ' Large decks can take a few minutes.' : '';
    return work(`${plan}, then writing the content${includeImages ? ' and finding images' : ''}...${extra}`, async () => {
      const body = { brief, slideCount, includeImages };
      if (sourceFile) {
        body.sourcePdf = await fileToBase64(sourceFile);
        body.sourceName = sourceFile.name;
      }
      const result = await (await postJson('/api/latex', body)).json();
      const themed = applyTheme(result.latex, getTheme(themeRef.current));
      const generatedImages = result.images || {};
      setLatexState(themed);
      setImages(generatedImages);
      setDeckState(EMPTY_DECK);
      if (config?.compile) await compileSource(themed, generatedImages);
      else report('The source is ready. Install a TeX compiler to build it here, or open it in Overleaf.');
    });
  }, [compileSource, config, report, work]);

  const compile = useCallback(
    () => work('Preparing the source...', () => compileSource(latex, images)),
    [compileSource, images, latex, work],
  );

  const importPdf = useCallback(
    file => work(`Importing ${file.name}...`, () => buildPowerPoint(file, null)),
    [buildPowerPoint, work],
  );

  const loadSample = useCallback(() => work('Loading the example...', async () => {
    const text = await (await request('/sample.tex')).text();
    setLatexState(applyTheme(text, getTheme(themeRef.current)));
    setImages({});
    report('Example loaded. Build it here or open it in Overleaf.');
  }), [report, work]);

  // A deck built from source is out of date once that source changes (for example a new theme).
  const outdated = deck.builtFrom !== null && deck.slides.length > 0 && deck.builtFrom !== latex;

  const value = useMemo(() => ({
    config, configError, latex, images, themeId, deck, busy, status, outdated,
    editLatex, chooseTheme, generate, compile, importPdf, loadSample, report,
  }), [config, configError, latex, images, themeId, deck, busy, status, outdated,
    editLatex, chooseTheme, generate, compile, importPdf, loadSample, report]);

  return <DeckContext.Provider value={value}>{children}</DeckContext.Provider>;
}

export function useDeck() {
  const context = useContext(DeckContext);
  if (!context) throw new Error('useDeck must be used inside DeckProvider.');
  return context;
}
