// Open a LaTeX project in Overleaf by POSTing a zip as a base64 data URL (https://www.overleaf.com/devs).
//
// Overleaf's server only accepts a form body of about 2 MB. A larger body (a deck with big pictures)
// arrives without its fields and Overleaf answers "The link to open this content on Overleaf was
// missing some required parameters". So pictures are shrunk to JPEGs until the project fits, and
// when even that is too big the project is sent without pictures (download the zip for those).

import { base64ToBytes, bytesToBase64, makeZip } from './zip.js';

const OVERLEAF_URL = 'https://www.overleaf.com/docs';
const BODY_LIMIT = 1_800_000; // characters of url-encoded form body, under Overleaf's ~2 MB
const SHRINK_STEPS = [
  { side: 1600, quality: 0.85 },
  { side: 1200, quality: 0.75 },
  { side: 900, quality: 0.65 },
  { side: 640, quality: 0.55 },
];

const zipUri = files => `data:application/zip;base64,${bytesToBase64(makeZip(files))}`;
const fits = uri => encodeURIComponent(uri).length < BODY_LIMIT;

/** Files of the project: main.tex plus every picture under its own name. */
export function projectFiles(source, images) {
  const files = [{ name: 'main.tex', data: new TextEncoder().encode(source) }];
  for (const [name, data] of Object.entries(images || {})) files.push({ name, data: base64ToBytes(data) });
  return files;
}

async function toJpeg(bytes, side, quality) {
  const bitmap = await createImageBitmap(new Blob([bytes]));
  const scale = Math.min(1, side / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(bitmap.width * scale));
  canvas.height = Math.max(1, Math.round(bitmap.height * scale));
  const context = canvas.getContext('2d');
  context.fillStyle = '#ffffff'; // diagrams are transparent PNGs; JPEG would turn that black
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close?.();
  const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', quality));
  return new Uint8Array(await blob.arrayBuffer());
}

/** The snip_uri value that fits Overleaf's limit, and how many pictures it carries. */
export async function overleafProject(source, images) {
  const files = projectFiles(source, images);
  const pictures = files.slice(1);
  let uri = zipUri(files);
  if (fits(uri)) return { uri, pictures: pictures.length, shrunk: false };

  for (const step of SHRINK_STEPS) {
    const smaller = [files[0]];
    for (const file of pictures) {
      try {
        // \includegraphics names pictures without an extension, so img3.png can become img3.jpg.
        smaller.push({ name: file.name.replace(/\.[^.]+$/, '') + '.jpg', data: await toJpeg(file.data, step.side, step.quality) });
      } catch {
        smaller.push(file); // a format the browser cannot draw is sent as it is
      }
    }
    uri = zipUri(smaller);
    if (fits(uri)) return { uri, pictures: pictures.length, shrunk: true };
  }
  return { uri: zipUri([files[0]]), pictures: 0, dropped: pictures.length };
}

/** Open a named tab now, while the click still counts as a user action, so popup blockers allow it. */
export function openOverleafTab() {
  return window.open('', 'overleaf-project');
}

/** Submit the project into the tab opened by openOverleafTab. */
export function submitToOverleaf(uri) {
  const form = document.createElement('form');
  form.method = 'post';
  form.action = OVERLEAF_URL;
  form.target = 'overleaf-project';
  form.style.display = 'none';
  for (const [name, value] of Object.entries({ snip_uri: uri, engine: 'pdflatex', main_document: 'main.tex' })) {
    const field = document.createElement('input');
    field.type = 'hidden';
    field.name = name;
    field.value = value;
    form.appendChild(field);
  }
  document.body.appendChild(form);
  form.submit();
  form.remove();
}
