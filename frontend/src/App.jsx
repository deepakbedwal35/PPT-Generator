import { useEffect } from 'react';
import { Route, Routes, useLocation } from 'react-router';
import Layout from './components/Layout.jsx';
import CreatePage from './pages/CreatePage.jsx';
import EditPage from './pages/EditPage.jsx';
import ImportPage from './pages/ImportPage.jsx';
import NotFoundPage from './pages/NotFoundPage.jsx';
import PrivacyPage from './pages/PrivacyPage.jsx';
import SlidesPage from './pages/SlidesPage.jsx';
import SourcePage from './pages/SourcePage.jsx';
import TermsPage from './pages/TermsPage.jsx';
import { site } from './site.js';

const titles = {
  '/': 'New deck',
  '/edit': 'Edit slides',
  '/source': 'Beamer source',
  '/slides': 'Slides',
  '/import': 'Convert a PDF to PowerPoint',
  '/privacy': 'Privacy policy',
  '/terms': 'Terms and conditions',
};

function PageTitle() {
  const { pathname } = useLocation();
  useEffect(() => {
    document.title = `${titles[pathname] || 'Page not found'} | ${site.name}`;
    window.scrollTo(0, 0);
  }, [pathname]);
  return null;
}

export default function App() {
  return (
    <>
      <PageTitle />
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<CreatePage />} />
          <Route path="edit" element={<EditPage />} />
          <Route path="source" element={<SourcePage />} />
          <Route path="slides" element={<SlidesPage />} />
          <Route path="import" element={<ImportPage />} />
          <Route path="privacy" element={<PrivacyPage />} />
          <Route path="terms" element={<TermsPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </>
  );
}
