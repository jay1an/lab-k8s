import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';
import assert from 'node:assert/strict';

const here = dirname(fileURLToPath(import.meta.url));
const app = resolve(here, '../..');
const read = (path) => readFileSync(resolve(app, path), 'utf8');
const workspace = read('templates/workspace.php');
const js = read('js/r46/workspace.js');
const css = read('css/r46/workspace.css');

assert.match(workspace, /Util::addStyle\('lab_papers', 'r46\/workspace'\)/);
assert.match(workspace, /Util::addScript\('lab_papers', 'r46\/workspace'\)/);
assert.match(workspace, /data-api-base="<\?php p\(/);
assert.match(workspace, /data-request-token="<\?php p\(/);
assert.match(js, /\/papers\?'/);
for (const endpoint of ['/me', '/papers/', '/files/init', '/files/chunk', '/files/complete', '/files/import', '/files/mkdir', '/files/rename', '/files/delete', '/download?fileId=', '/export', '/exports', '/directory?', '/assign']) {
  assert.ok(js.includes(endpoint), `missing endpoint ${endpoint}`);
}
for (const text of ['我的论文', '待我审核', '档案库', '师生管理', '发表年份', '备份状态', '退回原因', 'Documents 是个人 Nextcloud 空间', '拖入文件或目录', '从个人文件/公共库选择', '草稿', '归档失败']) {
  assert.ok(js.includes(text), `missing UI text ${text}`);
}
assert.ok(!js.includes('innerHTML'), 'do not use innerHTML for server data');
assert.ok(!/fixture|演示数据|__LAB_PAPERS_R46/.test(js) && !/fixture/.test(workspace), 'no production fixture path');
assert.ok(!js.includes('/files/download'), 'use unified /download endpoint');
assert.ok(js.includes('StreamingSha256') && !/file\.arrayBuffer\(\)/.test(js), 'hash incrementally, not whole file.arrayBuffer');
assert.ok(js.includes('advisorUid') && js.includes('authors') && js.includes('studentUid') && js.includes('advisorUids'), 'contract fields advisorUid/authors/assign');
assert.ok(js.includes('nextCursor') && js.includes('上传到') && js.includes('TEMPLATE_FOLDERS'), 'directory pagination and upload target');
assert.ok(js.includes('missingReasons') && js.includes('notes'), 'missing reasons kept separate from notes');
assert.ok(js.includes('nodeId') && js.includes('ot:fileid') === false && js.includes('oc:fileid'), 'DAV file id import');
assert.ok(js.includes('downloadUrl') && js.includes('processed') && js.includes('failed'), 'export polling terminal state');
assert.ok(!/sessionStorage|localStorage[^\n]*token|token[^\n]*localStorage/i.test(js), 'do not store tokens');
assert.ok(js.includes("lab_papers:r46:uploads:") && js.includes('persistItem') && js.includes('hydrateUploads'), 'persist minimal upload records');
assert.ok(js.includes('storageWarning') && js.includes('lp-restore-input') && js.includes('handleRestoreInput'), 'storage failure warning and file reselection');
assert.ok(js.includes('fileInPaper') && js.includes('files/cancel') && js.includes('identity_mismatch'), 'completed-response verification, cancel and identity checks');
assert.ok(js.includes('beforeunload') && js.includes('hasAnyPendingUploads'), 'unload guard when storage is unavailable');
assert.ok(js.includes('latestReturnInfo') && js.includes('formatTime') && js.includes('personText'), 'return reason, localized time and safe person names');
assert.ok(js.includes('独立备份未验证') && js.includes('审核通过，待接收'), 'workflow/backup labels');
assert.ok(js.includes('lp-file-input') && js.includes('lp-dir-input') && js.includes('添加文件'), 'file chooser buttons');
assert.ok(js.includes('hasDirtyDraft') && js.includes('state.drafts') && js.includes('captureFocus'), 'draft/focus protection');
assert.ok(js.includes('uploadQueues') && js.includes('queueKey') && js.includes('pendingUploads') && js.includes('submitBlocker'), 'per-paper/version upload queue and submit blocking');
assert.ok(js.includes('needs-file') && js.includes('重新选择文件') && js.includes('files/cancel'), 'reload recovery and registered cancel');
assert.ok(js.includes('abandonUpload') && js.includes('retryUpload') && js.includes('registered'), 'retry/abandon registered uploads');
assert.ok(js.includes("import: '导入'") && js.includes("complete: '上传完成'"), 'history import/complete translations');
assert.ok(js.includes("root.scrollTo({ top: 0"), 'mobile submit result visible');
assert.ok(js.includes('roleGuidance') && js.includes('state.profile.admin') && js.includes('state.scope = \'review\''), 'role guidance/default scope');
assert.ok(!/window\.location\s*=/.test(js), 'no direct auth redirect');
const realUi=read('tests/r46_ui/real-ui.cjs');
assert.ok(!/evaluate\(|force\s*:|setInputFiles/.test(realUi), 'browser regression uses real locator/keyboard/filechooser interactions');
assert.ok(!/remote\.php\/dav/.test(realUi), 'DAV is allowed in normal browser flow');
assert.ok(realUi.includes('files/init') && realUi.includes('files/chunk'), 'network failure and slow upload are exercised');
assert.match(css, /var\(--color-main-background\)/);
assert.match(css, /height: calc\(100dvh - var\(--header-height, 50px\)\)/);
assert.match(css, /overflow-y: auto/);
assert.match(css, /\.lp-has-detail \.lp-list-pane/);
assert.match(css, /@media \(max-width: 800px\)/);
assert.match(css, /overflow-wrap: anywhere/);
assert.match(css, /focus-visible/);
const portalLink = resolve(app, '../../../../platform/nextcloud/portal_link');
const portalInfo = readFileSync(resolve(portalLink, 'appinfo/info.xml'), 'utf8');
const portalApp = readFileSync(resolve(portalLink, 'lib/Controller/PageController.php'), 'utf8');
assert.match(portalInfo, /<navigations>[\s\S]*<navigation>[\s\S]*<route>portal_link\.page\.redirect<\/route>/);
assert.match(portalApp, /lab_portal_url/);
assert.match(portalApp, /https:/);
assert.ok(!/window\.location|javascript:|<script/i.test(portalApp), 'portal link is server redirect only');
console.log('R46 lab_papers UI static/contract checks PASS');
