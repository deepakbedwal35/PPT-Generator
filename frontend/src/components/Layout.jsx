import { Link, NavLink, Outlet } from 'react-router';
import { site } from '../site.js';
import { useDeck } from '../state/DeckContext.jsx';
import Logo from './Logo.jsx';
import StatusBar from './StatusBar.jsx';

const navItems = [
  { to: '/', label: 'Create', end: true },
  { to: '/edit', label: 'Edit' },
  { to: '/source', label: 'Beamer source' },
  { to: '/slides', label: 'Slides' },
  { to: '/import', label: 'Import PDF' },
];

function navClass({ isActive }) {
  return (
    'whitespace-nowrap border-b-2 px-1 py-4 text-sm font-medium transition-colors ' +
    (isActive ? 'border-accent text-ink' : 'border-transparent text-muted hover:text-ink')
  );
}

export default function Layout() {
  const { deck } = useDeck();
  return (
    <div className="flex min-h-screen flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:rounded-md focus:bg-white focus:px-3 focus:py-2">
        Skip to content
      </a>
      <header className="border-b border-line bg-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-8 px-4 sm:px-6">
          <Link to="/" className="flex items-center gap-2 py-3 font-semibold text-ink">
            <Logo />
            {site.name}
          </Link>
          <nav aria-label="Main" className="-mb-px flex gap-6 overflow-x-auto">
            {navItems.map(item => (
              <NavLink key={item.to} to={item.to} end={item.end} className={navClass}>
                {item.label}
                {item.to === '/slides' && deck.slides.length > 0 && (
                  <span className="ml-1.5 text-muted">({deck.slides.length})</span>
                )}
              </NavLink>
            ))}
          </nav>
        </div>
      </header>
      <StatusBar />
      <main id="main" className="mx-auto w-full max-w-7xl flex-1 px-4 py-8 sm:px-6 sm:py-10">
        <Outlet />
      </main>
      <footer className="border-t border-line bg-white">
        <div className="mx-auto flex max-w-7xl flex-col gap-3 px-4 py-6 text-sm text-muted sm:flex-row sm:items-center sm:justify-between sm:px-6">
          <p>
            &copy; {new Date().getFullYear()} {site.operator || site.name}
          </p>
          <nav aria-label="Legal" className="flex gap-5">
            <Link to="/privacy" className="hover:text-ink">Privacy policy</Link>
            <Link to="/terms" className="hover:text-ink">Terms and conditions</Link>
            {site.contactEmail && (
              <a href={`mailto:${site.contactEmail}`} className="hover:text-ink">Contact</a>
            )}
          </nav>
        </div>
      </footer>
    </div>
  );
}
