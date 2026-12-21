/** Tells the sidebar (and any list) that datasets were added, changed or deleted. */
const EVENT = "tidyset:datasets-changed";

export function notifyDatasetsChanged(): void {
  window.dispatchEvent(new Event(EVENT));
}

export function onDatasetsChanged(listener: () => void): () => void {
  window.addEventListener(EVENT, listener);
  return () => window.removeEventListener(EVENT, listener);
}
