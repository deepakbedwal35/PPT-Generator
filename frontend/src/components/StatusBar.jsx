import { useDeck } from '../state/DeckContext.jsx';

// One status line for every page, so progress and errors stay visible while moving around.
export default function StatusBar() {
  const { status, busy } = useDeck();
  const tone = status.error
    ? 'border-danger/30 bg-danger-soft text-danger'
    : 'border-line bg-accent-soft text-ink';
  return (
    <div role="status" aria-live="polite" className={status.message ? `border-b ${tone}` : ''}>
      {status.message && (
        <p className="mx-auto max-w-6xl px-4 py-2.5 text-sm sm:px-6">
          {busy && <span className="mr-2 font-medium">Working:</span>}
          {status.error && <span className="mr-2 font-medium">Error:</span>}
          {status.message}
        </p>
      )}
    </div>
  );
}
