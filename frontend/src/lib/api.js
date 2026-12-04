export const PPTX_TYPE = 'application/vnd.openxmlformats-officedocument.presentationml.presentation';

const GATEWAY = [502, 503, 504];
const RETRY_DELAYS = [2000, 5000]; // ms before the second and third try
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));

// A 502/503/504 that is not our server's own JSON error comes from the hosting proxy: the server was
// restarting, overloaded or dropped the connection. Those, and network failures, are retried.
export async function request(path, options) {
  for (let attempt = 0; ; attempt += 1) {
    let response;
    try {
      response = await fetch(path, options);
    } catch (error) {
      if (attempt < RETRY_DELAYS.length) {
        await wait(RETRY_DELAYS[attempt]);
        continue;
      }
      throw new Error('Could not reach the server. Check your connection and try again.');
    }
    if (response.ok) return response;
    const fromApp = (response.headers.get('Content-Type') || '').includes('application/json');
    const problem = fromApp ? await response.json().catch(() => ({})) : {};
    if (!fromApp && GATEWAY.includes(response.status) && attempt < RETRY_DELAYS.length) {
      await wait(RETRY_DELAYS[attempt]);
      continue;
    }
    const error = new Error(problem.error || (GATEWAY.includes(response.status)
      ? `The server is busy or restarting (${response.status}). Wait a minute and try again.`
      : `Request failed (${response.status}).`));
    error.status = response.status;
    error.code = problem.code || '';
    throw error;
  }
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
