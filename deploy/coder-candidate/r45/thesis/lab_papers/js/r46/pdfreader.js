// Nextcloud 34's embedded PDF.js uses newer built-ins than the web UI.
// Supply only the reader frame and its worker, never the parent Nextcloud page.
function support(scope) {
  for (const map of [scope.Map, scope.WeakMap]) {
    if (!map.prototype.getOrInsertComputed) {
      Object.defineProperty(map.prototype, 'getOrInsertComputed', {
        value(key, make) {
          if (!this.has(key)) this.set(key, make(key));
          return this.get(key);
        },
      });
    }
  }
  const bytes = scope.Uint8Array;
  if (!bytes.prototype.toHex) {
    Object.defineProperty(bytes.prototype, 'toHex', {
      value() {
        return Array.from(this, (byte) => byte.toString(16).padStart(2, '0')).join('');
      },
    });
  }
  // The viewer uses this for font table sizes and layout distances.
  if (!scope.Math.sumPrecise) {
    scope.Math.sumPrecise = (values) => {
      let total = 0;
      let correction = 0;
      for (const value of values) {
        const next = total + value;
        correction += Math.abs(total) >= Math.abs(value) ? total - next + value : value - next + total;
        total = next;
      }
      return total + correction;
    };
  }
}

function workerUrl(path) {
  const source = new URL(path, self.location.origin);
  if (source.origin !== self.location.origin || !source.pathname.endsWith('/files_pdfviewer/js/pdfjs/build/pdf.worker.mjs')) {
    throw new Error('Unexpected PDF worker');
  }
  return source.href;
}

// Legacy readers start this module as a worker before the installed PDF.js worker.
if (typeof WorkerGlobalScope !== 'undefined' && self instanceof WorkerGlobalScope) {
  support(self);
  await import(workerUrl(new URL(import.meta.url).searchParams.get('worker')));
}

export function configureReader(reader) {
  const paths = reader.document.head.dataset;
  let workerSrc = workerUrl(paths.workersrc);
  if (!reader.Map.prototype.getOrInsertComputed || !reader.Uint8Array.prototype.toHex || !reader.Math.sumPrecise) {
    support(reader);
    const worker = new URL(import.meta.url);
    worker.searchParams.set('worker', workerSrc);
    workerSrc = worker.href;
  }
  reader.PDFViewerApplicationOptions.setAll({
    workerSrc,
    cMapUrl: paths.cmapurl,
    standardFontDataUrl: paths.standardfontdataurl,
    imageResourcesPath: paths.imageresourcespath,
    iccUrl: paths.iccurl,
    wasmUrl: paths.wasmurl,
    externalLinkTarget: 2,
    enableScripting: false,
    annotationEditorMode: -1,
    disablePreferences: true,
    enablePermissions: true,
  });
}
