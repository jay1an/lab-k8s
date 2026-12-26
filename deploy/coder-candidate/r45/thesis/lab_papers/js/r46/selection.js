// Capture every browser handle while the drop event still owns the data.
// Directory readers may return several batches before the final empty one.
async function walk(entry, prefix, files) {
  if (entry.isFile) {
    const file = await new Promise((ok, fail) => entry.file(ok, fail));
    files.push({ file, path: prefix + file.name });
    return;
  }
  const reader = entry.createReader();
  for (;;) {
    const batch = await new Promise((ok, fail) => reader.readEntries(ok, fail));
    if (!batch.length) return;
    for (const child of batch) await walk(child, prefix + entry.name + '/', files);
  }
}

export async function droppedFiles(transfer) {
  const files = [];
  const entries = [];
  for (const item of Array.from(transfer?.items || [])) {
    if (item.kind !== 'file') continue;
    const entry = item.webkitGetAsEntry?.();
    if (entry) entries.push(entry);
    else {
      const file = item.getAsFile();
      if (file) files.push({ file, path: file.name });
    }
  }
  if (!files.length && !entries.length) {
    return Array.from(transfer?.files || [], (file) => ({ file, path: file.name }));
  }
  for (const entry of entries) await walk(entry, '', files);
  return files;
}

export function selectedFiles(input, directory) {
  const files = Array.from(input.files || [], (file) => ({
    file,
    path: directory && file.webkitRelativePath ? file.webkitRelativePath : file.name,
  }));
  input.value = '';
  return files;
}
