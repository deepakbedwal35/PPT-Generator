// Launch checklist. Run `npm run launch-check`; every item must pass before the site goes live.
import { existsSync, readFileSync } from 'node:fs';
import { site } from '../src/site.js';

const root = new URL('..', import.meta.url).pathname;
const read = path => (existsSync(root + path) ? readFileSync(root + path, 'utf8') : '');
const app = read('src/App.jsx');
const html = read('index.html');

const checks = [
  ['Custom domain set in src/site.js',
    /^(?!-)[a-z0-9-]+(\.[a-z0-9-]+)+$/i.test(site.domain) && !/localhost|example\.|\.local$/i.test(site.domain)],
  ['Operator name set in src/site.js', site.operator.trim().length > 1],
  ['Contact email set in src/site.js', /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(site.contactEmail)],
  ['Favicon files present', ['public/favicon.svg', 'public/favicon-32.png', 'public/apple-touch-icon.png'].every(f => existsSync(root + f))],
  ['Favicon linked in index.html', html.includes('href="/favicon.svg"') && html.includes('href="/apple-touch-icon.png"')],
  ['Privacy policy page routed', app.includes('path="privacy"') && existsSync(root + 'src/pages/PrivacyPage.jsx')],
  ['Terms and conditions page routed', app.includes('path="terms"') && existsSync(root + 'src/pages/TermsPage.jsx')],
  ['No "made with" tag', !/made with|built with|powered by/i.test(html + app + read('src/components/Layout.jsx'))],
];

let failed = 0;
for (const [name, ok] of checks) {
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}`);
  if (!ok) failed += 1;
}
if (failed) {
  console.error(`\n${failed} launch item(s) open. Do not launch yet.`);
  process.exit(1);
}
console.log('\nAll launch items pass.');
