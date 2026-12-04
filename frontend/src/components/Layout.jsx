import { Link, NavLink, Outlet } from 'react-router';
import { site } from '../site.js';
import { useDeck } from '../state/DeckContext.jsx';
import StatusBar from './StatusBar.jsx';

const navItems = [
  { to: '/', label: 'New', end: true },
  { to: '/edit', label: 'Edit' },
  { to: '/slides', label: 'Slides' },
  { to: '/source', label: 'LaTeX' },
  { to: '/import', label: 'PDF to PPT' },
];

function navClass({ isActive }) {
  return 'whitespace-nowrap py-4 text-sm ' + (isActive ? 'text-ink underline underline-offset-8' : 'text-muted hover:text-ink');
}

export default function Layout() {
  const { restored } = useDeck();
  return (
    <div className="flex min-h-screen flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:bg-white focus:px-3 focus:py-2">
        Skip to content
      </a>
      <header className="border-b border-line">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-7 px-4 sm:px-6">
          <Link to="/" className="py-4 font-serif text-lg text-ink">{site.name}</Link>
          <nav aria-label="Main" className="flex gap-5 overflow-x-auto">
            {navItems.map(item => (
              <NavLink key={item.to} to={item.to} end={item.end} className={navClass}>{item.label}</NavLink>
            ))}
          </nav>
        </div>
      </header>
      <StatusBar />
      <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-4 py-10 sm:px-6">
        {restored ? <Outlet /> : <p className="text-sm text-muted">Loading your deck...</p>}
      </main>
      <footer className="mx-auto flex w-full max-w-6xl flex-wrap gap-x-5 gap-y-1 px-4 py-6 text-xs text-muted sm:px-6">
        <span>&copy; {new Date().getFullYear()} {site.operator || site.name}</span>
        <Link to="/privacy" className="hover:text-ink">Privacy</Link>
        <Link to="/terms" className="hover:text-ink">Terms</Link>
        {site.contactEmail && <a href={`mailto:${site.contactEmail}`} className="hover:text-ink">Contact</a>}
      </footer>
    </div>
  );
}
