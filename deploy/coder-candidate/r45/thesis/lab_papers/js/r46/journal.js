// Server descriptors cover registered uploads on any device. The local journal
// bridges selection, hashing and a lost registration response. It stores neither
// file contents nor credentials. One key per item avoids cross-tab lost updates.
const PREFIX = 'lab_papers:r46:uploads:';

function valid(record) {
  return (
    typeof record?.id === 'string' &&
    record.id.length > 0 &&
    typeof record.paperId === 'string' &&
    Number.isInteger(record.version) &&
    typeof record.targetPath === 'string' &&
    record.targetPath.length > 0 &&
    Number.isSafeInteger(record.size) &&
    record.size >= 0 &&
    (!record.sha256 || /^[a-f0-9]{64}$/.test(record.sha256)) &&
    (!record.uploadId || /^[a-f0-9]{32}$/.test(record.uploadId))
  );
}

export function fileInPaper(paper, item) {
  // Filenames and lengths alone are not proof of a completed write.
  return Boolean(
    item.sha256 &&
      paper?.id === item.paperId &&
      paper.version === item.version &&
      paper.files?.some(
        (file) =>
          !file.isDir &&
          file.path === item.targetPath &&
          file.size === item.size &&
          file.sha256 === item.sha256,
      ),
  );
}

export function createJournal({ state }, storage = () => window.localStorage) {
  function access(operation) {
    const uid = state.profile?.uid;
    if (!uid) return;
    try {
      return operation(storage(), PREFIX + encodeURIComponent(uid));
    } catch {
      state.storageWarning = true;
    }
  }

  function persistItem(item) {
    const { id, paperId, version, targetPath, size, sha256, uploadId } = item;
    access((store, key) =>
      store.setItem(
        key + ':' + id,
        JSON.stringify({
          id,
          paperId,
          version,
          targetPath,
          size,
          sha256,
          uploadId,
        }),
      ),
    );
  }

  function removePersisted(id) {
    access((store, key) => store.removeItem(key + ':' + id));
  }

  // Migrate this browser's original array lazily. Keep the array on a partial
  // write, quota error or corrupt record so valid resumes are never discarded.
  function migrate(store, key) {
    const old = store.getItem(key);
    if (!old) return;
    const records = JSON.parse(old);
    if (!Array.isArray(records)) throw new Error('无法读取旧版上传记录');
    for (const record of records) {
      if (!valid(record)) throw new Error('上传记录不完整');
      const target = key + ':' + record.id;
      if (!store.getItem(target)) store.setItem(target, JSON.stringify(record));
    }
    store.removeItem(key);
  }

  function recordsFor(paper) {
    const items = [];
    access((store, key) => {
      try {
        migrate(store, key);
      } catch {
        state.storageWarning = true;
      }
      for (let index = 0; index < store.length; index++) {
        const name = store.key(index);
        if (!name?.startsWith(key + ':')) continue;
        try {
          const record = JSON.parse(store.getItem(name));
          if (!valid(record) || name !== key + ':' + record.id) {
            state.storageWarning = true;
            continue;
          }
          if (record.paperId === paper.id && record.version === paper.version) items.push(record);
        } catch {
          state.storageWarning = true;
        }
      }
    });
    return items;
  }

  return { recordsFor, persistItem, removePersisted, fileInPaper };
}
