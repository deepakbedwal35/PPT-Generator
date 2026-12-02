export const PPTX_TYPE = 'application/vnd.openxmlformats-officedocument.presentationml.presentation';

export async function request(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    throw new Error(problem.error || `Request failed (${response.status}).`);
  }
  return response;
}

export function postJson(path, body) {
  return request(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

export function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(',', 2)[1]);
    reader.onerror = () => reject(new Error(`Could not read ${file.name}.`));
    reader.readAsDataURL(file);
  });
}

export function base64ToBlob(base64, type) {
  const bytes = atob(base64);
  const binary = new Uint8Array(bytes.length);
  for (let i = 0; i < bytes.length; i += 1) binary[i] = bytes.charCodeAt(i);
  return new Blob([binary], { type });
}

export function downloadText(text, filename) {
  const url = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const MB = 1024 * 1024;
export const MAX_PDF = 60 * MB;
