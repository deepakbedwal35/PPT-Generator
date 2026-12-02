// Fails the build when the site's source contains patterns this project does not allow.
// Runs automatically before `npm run build`.
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';

const root = new URL('..', import.meta.url).pathname;
const files = [join(root, 'index.html'), ...walk(join(root, 'src'))];

const rules = [
  [/—/, 'em dash'],
  [/–/, 'en dash'],
  [/\p{Extended_Pictographic}/u, 'emoji'],
  [/gradient/i, 'gradient'],
  [/\b(?:purple|violet|fuchsia|indigo)-\d{2,3}\b/, 'purple-family color'],
  [/rounded-full/, 'pill-shaped element'],
  [/animate-(?:bounce|ping|pulse|spin)|@keyframes/, 'animation'],
  [/cursor:\s*url|mousemove/i, 'custom cursor effect'],
  [/made with|built with|powered by|lovable|v0\.dev|bolt\.new/i, 'made-with tag'],
  [/testimonial|trusted by|\d[\d,.]*\s*k?\+?\s+(?:users|customers|teams|companies|decks created)/i, 'review or usage claim'],
  [/lorem ipsum|placeholder text|todo:/i, 'unfinished copy'],
  [/unleash|supercharge|revolutioni[sz]e|seamless(?:ly)?|game[- ]changer|next[- ]level|effortless(?:ly)?|cutting[- ]edge/i, 'filler marketing phrase'],
];

const problems = [];
for (const file of files) {
  readFileSync(file, 'utf8').split('\n').forEach((line, index) => {
    for (const [pattern, name] of rules) {
      if (pattern.test(line)) problems.push(`${relative(root, file)}:${index + 1}  ${name}: ${line.trim().slice(0, 100)}`);
    }
  });
}

if (problems.length) {
  console.error(`Copy check failed (${problems.length}):\n${problems.join('\n')}`);
  process.exit(1);
}
console.log(`Copy check passed (${files.length} files).`);

function walk(dir) {
  return readdirSync(dir).flatMap(name => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return walk(path);
    return /\.(jsx?|css|json|html)$/.test(name) && !/\.test\.js$/.test(name) ? [path] : [];
  });
}
