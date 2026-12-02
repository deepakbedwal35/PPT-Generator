import { Link } from 'react-router';
import PageHeader from '../components/PageHeader.jsx';
import { textLink } from '../components/ui.js';

export default function NotFoundPage() {
  return (
    <PageHeader title="Page not found">
      There is no page at this address. <Link to="/" className={textLink}>Start a new deck</Link>.
    </PageHeader>
  );
}
