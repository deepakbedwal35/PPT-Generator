// Keeps the current deck in the browser (IndexedDB), so a page refresh does not lose the slides,
// the pictures or the built PDF and PowerPoint files. IndexedDB is used instead of localStorage
// because slide previews and files are several megabytes.

const DB_NAME = 'deck-maker';
const STORE = 'state';
const KEY = 'current';

function open() {
  return new Promise((resolve, reject) => {
    if (typeof indexedDB === 'undefined') {
      reject(new Error('IndexedDB is not available.'));
      return;
    }
    const request = indexedDB.open(DB_NAME, 1);
    request.onupgradeneeded = () => request.result.createObjectStore(STORE);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function run(mode, action) {
  const db = await open();
  try {
    return await new Promise((resolve, reject) => {
      const tx = db.transaction(STORE, mode);
      const result = action(tx.objectStore(STORE));
      tx.oncomplete = () => resolve(result?.result);
      tx.onerror = () => reject(tx.error);
      tx.onabort = () => reject(tx.error);
    });
  } finally {
    db.close();
  }
}

export async function loadSaved() {
  try {
    return (await run('readonly', store => store.get(KEY))) || null;
  } catch {
    return null;
  }
}

export async function save(state) {
  try {
    await run('readwrite', store => store.put(state, KEY));
  } catch {
    // Private windows or a full disk: the app still works, it just will not survive a refresh.
  }
}

export async function clearSaved() {
  try {
    await run('readwrite', store => store.delete(KEY));
  } catch {
    // nothing saved
  }
}

// The Create form is small, so it goes in localStorage.
const DRAFT_KEY = 'deck-maker:draft';

export function loadDraft() {
  try {
    return JSON.parse(localStorage.getItem(DRAFT_KEY)) || null;
  } catch {
    return null;
  }
}

export function saveDraft(draft) {
  try {
    localStorage.setItem(DRAFT_KEY, JSON.stringify(draft));
  } catch {
    // ignore
  }
}

export function clearDraft() {
  try {
    localStorage.removeItem(DRAFT_KEY);
  } catch {
    // ignore
  }
}
