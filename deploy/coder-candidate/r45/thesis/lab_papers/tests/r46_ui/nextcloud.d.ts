/// <reference lib="webworker" />

// Nextcloud injects OC on the host page. PDF.js emits this event into the
// parent document before it starts the viewer in its own browsing context.
interface Window {
  OC: { generateUrl(path: string): string }
}
interface DocumentEventMap {
  webviewerloaded: CustomEvent<{ source: Window }>
}
