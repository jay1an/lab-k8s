// Nextcloud returns the requested folder itself in a Depth: 1 response.
// Compare the full decoded parent so that a nested folder with the same name
// remains selectable and the root is never traversed as its own child.
const DAV = 'DAV:';
const OC = 'http://owncloud.org/ns';
const properties =
  '<d:propfind xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns">' +
  '<d:prop><d:resourcetype/><d:getcontentlength/><oc:fileid/></d:prop></d:propfind>';

export function childName(parent, href) {
  if (!href) return null;
  try {
    const child = new URL(href, parent);
    if (child.origin !== parent.origin) return null;
    const path = decodeURIComponent(child.pathname).replace(/\/+$/, '');
    const prefix = decodeURIComponent(parent.pathname).replace(/\/+$/, '') + '/';
    if (!path.startsWith(prefix)) return null;
    const name = path.slice(prefix.length);
    return name && !name.includes('/') ? name : null;
  } catch {
    return null;
  }
}

function parseListing(xml, url, path) {
  if (xml.getElementsByTagName('parsererror').length) throw new Error('未能读取文件列表，请刷新重试。');
  const entries = [];
  for (const node of xml.getElementsByTagNameNS(DAV, 'response')) {
    const name = childName(url, node.getElementsByTagNameNS(DAV, 'href')[0]?.textContent);
    if (!name) continue;
    const isDir = node.getElementsByTagNameNS(DAV, 'collection').length > 0;
    const fileId = node.getElementsByTagNameNS(OC, 'fileid')[0]?.textContent?.trim();
    const size = Number(node.getElementsByTagNameNS(DAV, 'getcontentlength')[0]?.textContent || 0);
    entries.push({ name, path: path ? path + '/' + name : name, isDir, fileId, size });
  }
  return entries.sort(
    (a, b) =>
      Number(b.isDir) - Number(a.isDir) || a.name.localeCompare(b.name, 'zh-Hans-CN', { numeric: true }),
  );
}

export function createListing({ apiBase, requestToken, state }) {
  const base = new URL(apiBase, location.href);
  const webroot = base.pathname.split(/(?:\/index\.php)?\/apps\/lab_papers\//)[0];
  return async function list(path) {
    const uid = state.profile?.uid;
    if (!uid) throw new Error('请先登录网盘。');
    const suffix = [uid, ...path.split('/').filter(Boolean)].map(encodeURIComponent).join('/');
    const url = new URL(webroot + '/remote.php/dav/files/' + suffix + '/', location.origin);
    const res = await fetch(url, {
      method: 'PROPFIND',
      credentials: 'same-origin',
      redirect: 'error',
      headers: { Depth: '1', 'Content-Type': 'application/xml', requesttoken: requestToken },
      body: properties,
    });
    if (res.status !== 207) throw new Error('无法读取目录，请检查访问权限或刷新重试。');
    return parseListing(new DOMParser().parseFromString(await res.text(), 'application/xml'), url, path);
  };
}

// Enumerate before asking for confirmation. An unreadable directory must not
// turn into a successful partial copy. Symlinked collections may share an ID.
export async function directoryPlan(folder, list, active) {
  const pending = [folder],
    visited = new Set(),
    files = [];
  while (pending.length) {
    if (!active()) return [];
    const dir = pending.pop();
    if (!dir.fileId || visited.has(dir.fileId)) throw new Error('目录无法辨认或重复出现，请单独选择文件。');
    visited.add(dir.fileId);
    for (const entry of await list(dir.path)) {
      if (entry.isDir) pending.push(entry);
      else files.push({ ...entry, relative: folder.name + entry.path.slice(folder.path.length) });
    }
  }
  return files;
}
