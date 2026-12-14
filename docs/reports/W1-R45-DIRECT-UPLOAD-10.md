# W1 R45-10：真实浏览器公共库目录与上传反馈

- 工作树 `/home/jay1an/coder/worktrees/w1-platform-storage`
- 起点 `db0c7fa0`；产品/测试/证据提交 **`50967ae0`**（本报告另行提交）
- 仅改 `deploy/platform/nextcloud/library/` 与本报告；无 sudo/现场/NAS/中央写入

## 1. 修复

- `app/js/library.js` 从 `document.head.dataset.requesttoken || OC.requestToken` 取当前会话令牌，
  只放在 `requesttoken` header；同源 DAV PROPFIND 另带 `X-Requested-With: XMLHttpRequest`，
  状态 GET/上传 POST 均携带。令牌不进 URL、日志或跨域请求；CSRF/组检查和只读授权未关闭。
- 页面支持 `?path=` 安全相对路径，Files 目录链接进入子目录时打开同一目标路径。
- 下载链接使用同源 DAV URL + `?download=1`/`download` 属性，由浏览器自身会话认证。
- `app/js/files.js` 按当前 `/apps/files` 的 `dir` 动态更新：datasets→models 切换会改链接；
  进入子目录生成 `?path=...`；切换到根/私人目录会移除旧链接。
- 冲突/失败结果的「重试」按钮调用 `/api/retry` 后轮询 `/api/status`，更新结果文字并在仍
  冲突时保留重试按钮，不再只提示“已请求”。

## 2. 浏览器复跑命令与结果

```sh
cd /home/jay1an/coder/worktrees/w1-platform-storage/deploy/platform/nextcloud/library
NO_PROXY=127.0.0.1 python3 -IB /home/jay1an/coder/development/scripts/review/r45/cloud-library-browser.py
NO_PROXY=127.0.0.1 python3 -B browser_extra_test.py
NO_PROXY=127.0.0.1 python3 -B browser_conflict_test.py
```

中央 Chromium 上传脚本：

```text
PROPFIND /remote.php/dav/files/student1/datasets/ 207
POST .../api/init 200
POST .../api/chunk 200
POST .../api/complete 200
GET .../api/status 200
PROPFIND ... 207
PASS Chromium public upload
```

`browser_extra_test.py`（真实 Files 页面、下载事件、冲突重试）：

```text
PROPFIND /datasets/sub/ 207
datasetsHref = /index.php/apps/lab_library/datasets?path=sub
modelsHref   = /index.php/apps/lab_library/models
privateLinkCount = 0
downloadEvent true; downloadBytes 14; download_match True
before/after = 同名冲突，未发布：conflict.txt（同名文件已存在...）重试
retryButtons = 1
```

`browser_conflict_test.py`：点击重试后 before/after 仍显示同名冲突状态和 1 个重试按钮，
没有把“已请求重试”当成完成。

证据：`deploy/platform/nextcloud/library/evidence-r45-browser-10.txt`

## 3. HTTP/API 回归（保留）

此前正式 `app_integration_test.py` 结果保持：页面/导航 200，教师 403，撤权 403，冲突/重试，
分片中断和完成，100 MiB/SHA，旧文件保持，公开已有 PUT 403；`test_publisher test_provision`：
21 tests OK。浏览器测试使用临时实例，结束后清理；未改旧发布器、现场定时器或过渡数据。

## 4. 未通过/现场边界

1. 本轮浏览器证据均在隔离 Nextcloud 34.0.6/SQLite/测试用户上；真实 OIDC、真实
   `ra-app`/NAS/Apache/PHP 配置和现场定时器未执行。
2. 现场 `staging_root` 权限、发布器共享读取、真实 provider 学生组 ID 未现场验证。
3. 浏览器下载通过 DOM click 触发（Playwright 定位器 click 会等待 Nextcloud 下载导航），
   实际浏览器下载事件和字节比较通过；现场仍需确认浏览器下载/认证行为。
4. 应用前端仍有目录/进度等交互，当前仅 Chromium 自动化覆盖上传、Files 路径切换、下载与
   冲突重试；未做人工完整 UI 视觉巡检。
5. 未启用生产 App、未停止或迁移旧 `Library Uploads`，未改现场发布器或中央服务。
