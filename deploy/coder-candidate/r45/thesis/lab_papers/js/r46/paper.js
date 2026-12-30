function h(tag, attrs, ...children) {
  const node = document.createElement(tag);
  if (attrs) {
    for (const [key, value] of Object.entries(attrs)) {
      if (value === null || value === undefined || value === false) continue;
      if (key === 'class') node.className = value;
      else if (key === 'text') node.textContent = value;
      else if (key.startsWith('on') && typeof value === 'function')
        node.addEventListener(key.slice(2).toLowerCase(), value);
      else if (key === 'dataset') Object.assign(node.dataset, value);
      else node.setAttribute(key, value === true ? '' : String(value));
    }
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

function label(value, map) {
  return map[value] || value || '未知';
}
const PUBLICATION = {
  planned: '准备投稿',
  submitted: '已投稿',
  accepted: '已录用',
  published: '已发表',
  withdrawn: '已撤稿/终止',
};
const WORKFLOW = {
  draft: '草稿',
  review: '待导师审核',
  returned: '已退回，待补交',
  queued: '审核通过，待接收',
  archived: '已归档',
  failed: '归档失败',
};
const ACTION_LABELS = {
  create: '创建',
  save: '保存',
  submit: '提交审核',
  withdraw: '撤回',
  finish: '结束本次送审，转为草稿',
  return: '退回',
  approve: '审核通过',
  revise: '创建新版本',
  reassign: '改派导师',
  retry: '重试归档',
  archive: '归档',
  restore: '恢复',
  import: '导入',
  complete: '上传完成',
  mkdir: '新建目录',
  rename: '移动或重命名',
  delete: '删除材料',
};
const TEMPLATE_FOLDERS = [
  '01-论文材料',
  '02-原始数据',
  '03-处理后数据',
  '04-实验代码',
  '05-模型与参数',
  '06-实验结果',
  '07-投稿与录用材料',
  '08-其他材料',
];
const PAPER_TEXT = '01-论文材料';
// These are the two categories for which a specific reason can replace files.
const RESEARCH_MATERIALS = [
  {
    folder: '02-原始数据',
    field: 'missingData',
    id: 'lp-missing-data',
    example: '例如，理论推导未采集实验数据',
  },
  {
    folder: '04-实验代码',
    field: 'missingCode',
    id: 'lp-missing-code',
    example: '例如，研究采用手工标注，未编写程序',
  },
];
const BACKUP = {
  unverified: '独立备份未验证',
  unknown: '独立备份未验证',
  none: '尚无备份记录',
  pending: '备份进行中',
  verified: '独立备份已验证',
  success: '独立备份已验证',
  failed: '备份失败',
  stale: '备份记录过期',
};

function personText(value, fallback) {
  if (value === null || value === undefined || value === '') return fallback || '账号不可用';
  if (typeof value === 'string' || typeof value === 'number') return String(value);
  if (typeof value === 'object') return value.name || fallback || '姓名待补';
  return fallback || '账号不可用';
}

function personBaseOptionLabel(value, candidates) {
  const name = personText(value, '姓名待补');
  const sameName = (candidates || []).filter((c) => personText(c, '') === name).length > 1;
  if (!sameName) return name;
  const hints = [];
  if (value && value.named === false) hints.push('姓名未核实');
  if (value && value.active === false) hints.push('已停用');
  if (value && value.student && !value.teacher) hints.push('学生');
  if (value && value.admin) hints.push('管理员');
  return name + (hints.length ? '（' + hints.join('，') + '）' : '');
}

function personOptionLabel(value, candidates) {
  const list = candidates || [];
  const base = personBaseOptionLabel(value, list);
  const count = list.filter((c) => personBaseOptionLabel(c, list) === base).length;
  return count > 1 ? base + '（同名，无法仅凭姓名区分）' : base;
}

function isAmbiguousPerson(value, candidates) {
  const list = candidates || [];
  const base = personBaseOptionLabel(value, list);
  return list.filter((c) => personBaseOptionLabel(c, list) === base).length > 1;
}

function authorsText(authors) {
  if (Array.isArray(authors))
    return authors
      .map((a) => personText(a, ''))
      .filter(Boolean)
      .join('、');
  return personText(authors, '—');
}

function actionText(action) {
  if (!action) return '操作';
  if (typeof action === 'object') return action.label || ACTION_LABELS[action.name] || '操作';
  return ACTION_LABELS[action] || String(action);
}

function formatTime(value) {
  if (!value) return '时间未记录';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  const pad = (n) => String(n).padStart(2, '0');
  return (
    date.getFullYear() +
    '-' +
    pad(date.getMonth() + 1) +
    '-' +
    pad(date.getDate()) +
    ' ' +
    pad(date.getHours()) +
    ':' +
    pad(date.getMinutes())
  );
}

function latestReturnInfo(paper) {
  if (!paper || (paper.state !== 'returned' && !(paper.state === 'review' && 'reviewChanges' in paper)))
    return null;
  const history = Array.isArray(paper.history) ? paper.history : [];
  let event = null;
  for (const item of history) {
    if (item?.action === 'finish' || item?.action === 'revise') event = null;
    if (item?.action === 'return' && (!item.version || item.version === paper.version)) event = item;
  }
  if (!event) return null;
  let reason = event.reason || '';
  if (!reason) {
    const notifications = Array.isArray(paper.notifications) ? paper.notifications : [];
    const matches = notifications.filter(
      (n) =>
        n &&
        (n.type === 'returned' || n.type === 'return') &&
        n.message &&
        (!n.version || n.version === event.version),
    );
    if (matches.length) reason = matches[matches.length - 1].message;
  }
  return {
    reason: String(reason || '导师未填写文字意见，请查看历史记录。'),
    actor: personText(event.actor),
    at: formatTime(event.at),
    version: event.version,
  };
}
function canWrite(p) {
  return Boolean(
    p && Array.isArray(p.actions) && p.actions.some((a) => (typeof a === 'string' ? a : a.name) === 'save'),
  );
}

function relativeFilePath(path, folder) {
  const full = String(path || '');
  if (folder && full.startsWith(folder + '/')) return full.slice(folder.length + 1);
  return full;
}

function fileGroups(p) {
  const all = Array.isArray(p.files) ? p.files : [];
  const buckets = new Map();
  for (const f of all) {
    const path = String(f.path || f.name || '');
    if (!path) continue;
    const top = path.split('/')[0];
    const folder = TEMPLATE_FOLDERS.includes(top) ? top : '';
    if (folder && path === folder) continue;
    if (!buckets.has(folder)) buckets.set(folder, []);
    buckets.get(folder).push(f);
  }
  return [...TEMPLATE_FOLDERS, '']
    .filter((folder) => buckets.has(folder))
    .map((folder) => {
      const entries = buckets.get(folder);
      const files = entries.filter((f) => !f.isDir);
      return {
        folder,
        label: folder ? CATEGORY_LABELS[folder] || folder : '其他',
        entries,
        files,
        size: files.reduce((sum, f) => sum + Number(f.size || 0), 0),
      };
    });
}

function shortUploadPath(path) {
  const full = String(path || '');
  const top = full.split('/')[0];
  if (TEMPLATE_FOLDERS.includes(top))
    return (CATEGORY_LABELS[top] || top) + ' / ' + relativeFilePath(full, top);
  return full;
}

function fileSize(size) {
  const n = Number(size || 0);
  if (n < 1024) return n + ' B';
  if (n < 1024 * 1024) return (n / 1024).toFixed(1) + ' KiB';
  if (n < 1024 ** 3) return (n / 1024 ** 2).toFixed(1) + ' MiB';
  if (n < 1024 ** 4) return (n / 1024 ** 3).toFixed(1) + ' GiB';
  return (n / 1024 ** 4).toFixed(1) + ' TiB';
}

const CATEGORY_LABELS = {
  '01-论文材料': '论文材料',
  '02-原始数据': '原始数据',
  '03-处理后数据': '处理后数据',
  '04-实验代码': '实验代码',
  '05-模型与参数': '模型与参数',
  '06-实验结果': '实验结果',
  '07-投稿与录用材料': '投稿与录用材料',
  '08-其他材料': '其他材料',
};

function parseReasons(list) {
  let data = '',
    code = '';
  const others = [];
  for (const raw of Array.isArray(list) ? list : []) {
    const text = String(raw || '').trim();
    if (!text) continue;
    const dm = text.match(/^\s*(数据|科研数据|data)\s*[:：]\s*(.*)$/isu);
    const cm = text.match(/^\s*(代码|实验代码|code)\s*[:：]\s*(.*)$/isu);
    if (dm) data = dm[2].trim();
    else if (cm) code = cm[2].trim();
    else others.push(text);
  }
  return { data, code, others };
}

function buildReasons(w) {
  const out = Array.isArray(w.otherReasons) ? [...w.otherReasons] : [];
  const data = String(w.missingData || '').trim();
  const code = String(w.missingCode || '').trim();
  if (data) out.push('数据：' + data);
  if (code) out.push('代码：' + code);
  return out;
}

function specificReasonValid(value) {
  const text = String(value || '').trim();
  if (Array.from(text).length < 2) return false;
  return !['不适用', '无', '没有', 'none', 'n/a', 'na', '不采集'].includes(text.toLowerCase());
}

function categoryFiles(p, category) {
  return (p.files || []).filter((f) => !f.isDir && String(f.path || '').startsWith(category + '/'));
}

// One folder picker for uploading, creating a directory and moving a file.
// It includes implicit parents of dropped files and excludes a moving subtree.
function folderPicker(p, onChange, moving = null) {
  const folders = new Set(TEMPLATE_FOLDERS);
  for (const file of p.files || []) {
    const path = file.path;
    if (!path) continue;
    if (moving?.isDir && (path === moving.path || path.startsWith(moving.path + '/'))) continue;
    // A dropped folder may have child files without a separate directory entry.
    const parts = path.split('/');
    if (!file.isDir) parts.pop();
    for (let i = 1; i <= parts.length; i++) folders.add(parts.slice(0, i).join('/'));
  }

  const subdir = h('select', { name: 'folder' });
  const location = h('label', { class: 'lp-field' }, h('span', null, '子目录'), subdir);

  function select(base, preferred = base) {
    const options = [...folders].filter((path) =>
      base ? path.startsWith(base + '/') : !TEMPLATE_FOLDERS.includes(path.split('/')[0]),
    );
    subdir.replaceChildren(h('option', { value: base }, '当前分类下'));
    for (const path of options.sort((a, b) => a.localeCompare(b, 'zh-CN'))) {
      subdir.append(h('option', { value: path }, relativeFilePath(path, base)));
    }
    location.hidden = options.length === 0;
    subdir.value = options.includes(preferred) ? preferred : base;
    onChange(subdir.value);
  }

  subdir.addEventListener('change', () => onChange(subdir.value));
  return { location, select };
}

function materialDestination(p, target, onChange, moving) {
  const { location, select } = folderPicker(p, onChange, moving);
  const top = target.split('/')[0];
  const category = h('select', { name: 'category' });
  for (const dir of TEMPLATE_FOLDERS) {
    category.append(h('option', { value: dir }, CATEGORY_LABELS[dir]));
  }
  // Only older records may already be outside the eight categories.
  if (!TEMPLATE_FOLDERS.includes(top)) category.append(h('option', { value: '' }, '其他'));
  category.value = TEMPLATE_FOLDERS.includes(top) ? top : '';
  category.addEventListener('change', () => select(category.value));
  select(category.value, target);
  return h(
    'div',
    { class: 'lp-category-head' },
    h('label', { class: 'lp-field' }, h('span', null, '材料类别'), category),
    location,
  );
}

// The export view must not mistake the first N pages for a complete list.
// A concurrent edit can move a paper across an offset boundary. Stop on
// a repeated ID, total change or stalled cursor instead of dropping a record.
export async function readPaperPages(fetchPage) {
  const all = [];
  const ids = new Set();
  const cursors = new Set();
  let expected;
  let cursor = '';
  const changed = () => new Error('读取期间论文列表有变化，请刷新后重试。');
  do {
    const data = await fetchPage(cursor);
    if (data === null) return null;
    const items = Array.isArray(data) ? data : data.items;
    const total = Array.isArray(data) ? items.length : data.total;
    if (!Array.isArray(items) || !Number.isSafeInteger(total) || total < 0) throw changed();
    if (expected === undefined) expected = total;
    if (expected !== total) throw changed();
    for (const paper of items) {
      if (!paper?.id || ids.has(paper.id)) throw changed();
      ids.add(paper.id);
      all.push(paper);
    }
    cursor = data.nextCursor || '';
    if (cursor) {
      if (!items.length || all.length >= total || cursors.has(cursor)) throw changed();
      cursors.add(cursor);
    }
  } while (cursor);
  if (all.length !== expected) throw changed();
  return all;
}

export {
  BACKUP,
  CATEGORY_LABELS,
  PAPER_TEXT,
  RESEARCH_MATERIALS,
  PUBLICATION,
  TEMPLATE_FOLDERS,
  WORKFLOW,
  actionText,
  authorsText,
  buildReasons,
  canWrite,
  categoryFiles,
  fileGroups,
  fileSize,
  folderPicker,
  formatTime,
  h,
  isAmbiguousPerson,
  label,
  latestReturnInfo,
  materialDestination,
  parseReasons,
  personOptionLabel,
  personText,
  relativeFilePath,
  shortUploadPath,
  specificReasonValid,
};
