import { useDeck } from '../state/DeckContext.jsx';

// One status line under the header, so progress and errors stay visible on every page.
export default function StatusBar() {
  const { status } = useDeck();
  if (!status.message) return <div role="status" aria-live="polite" />;
  return (
    <div role="status" aria-live="polite" className={status.error ? 'bg-danger-soft text-danger' : 'bg-accent-soft text-ink'}>
      <p className="mx-auto max-w-6xl px-4 py-2 text-sm sm:px-6">{status.message}</p>
    </div>
  );
}
