# W2 R45 论文归档收尾（03）

源码提交：`024ba736`。从 `486e1eb1` 继续；仅改 `deploy/coder-candidate/r45` 与报告，
未 sudo、未写现场、NAS、历史档案或真实 watcher。

## 复跑结果

```bash
cd /home/jay1an/coder/worktrees/w2-round6-auth-evidence
python3 -B /home/jay1an/coder/development/scripts/review/r45/cloud-edge.py W2
# exit 0

python3 -B /home/jay1an/coder/development/scripts/review/r45/cloud-regression.py W2
# second PUT 201 archive 409 new files in first batch []

cd deploy/coder-candidate/r45/thesis
python3 -B -m unittest -v test_workflow
# Ran 9 tests ... OK

GF_ZIP=/home/jay1an/coder/development/target/r45-cloud-03-qa/groupfolders-22.0.7.zip \
NO_PROXY=127.0.0.1 bash run-nextcloud-integration.sh
# R45 Nextcloud integration PASS: 34.0.6 + groupfolders 22.0.7, WebDAV/isolated archive
```

## 保留名与交付字节

- `MANIFEST.json` 是保留元数据名：
  - 参考服务 PUT 返回 409，归档前再次拒绝；
  - `nextcloud_thesis.py` 在排队前返回 `{"status":"reserved",...}`，不创建接收目录/
    清单，不覆盖学生载荷；
  - 中央 `cloud-edge.py` 已复现并通过。
- 参考服务测试覆盖中文、空格、含 `#` 文件名，PUT/GET 字节一致；
- 集成脚本在真实 Nextcloud WebDAV 上传 `MANIFEST.json`，以教师凭据归档返回 reserved，
  接收目录不生成；学生尝试归档返回 permission 拒绝；
- 首批冻结：追加 b.pdf 后归档返回 409，首批文件/清单不变；并发确认 200/202 串行；
  失败重试不污染旧批次；临时目录隐藏，交付使用同卷 rename。

## 真实教师权限

`nextcloud_thesis.py` 不再仅凭“能读目录/命令行 --teacher”：

- 先用实际 Nextcloud OCS `/ocs/v2.php/cloud/user` 核对已认证用户 id；
- 必须包含 `lab-teachers` 组，否则输出 `stage=permission` 并退出 1；
- 真实集成实例验证：
  - teacher 归档 s1/s2 成功；
  - admin2（教师组 + 指定 Nextcloud admin）可归档；
  - s1 学生自行归档被拒；
  - platform 仅普通平台用户无教师组，被拒；
- 学生读 s1、教师读 s1/s2、跨学生读取 404、删除 403 均经真实
  `/remote.php/dav/files/` 验证。

## 身份开通/改组/撤权

- 已实际验证的：隔离 Nextcloud 中断言组撤销后旧 token（参考服务）与真实组文件夹权
  限隔离；中央隔离 Keycloak/Nextcloud 的 `/lab-students`/`/lab-teachers` 登录、角色
  切换、旧组清理与撤权证据沿用第三次复审（`target/review-r45.Q8MXYK2w`）。
- 本仓库未重新实现 Keycloak 管理 API 的批量开通脚本；现场开通/改组仍使用中央
  `scripts/operations/nextcloud-pilot.py`、`nextcloud-r22.py`、`nextcloud-roles.py`，
  按不可变 subject/emailVerified 核对，不按同名绑定。此为现场待办，不由本隔离脚本代替。
- 平台管理员不自动教师/网盘管理员；r8-admin 需显式教师/资料/站点组，r45-teacher 仅教师。

## 部署/回退边界

- 学生组与 groupfolder 一一对应；学生 group write（无 delete/share），教师组 read；
  个人文件与历史论文/最终归档分离，不接公共共享目录。
- 回退：移除 Keycloak 学生/教师组、Nextcloud 本地组/groupfolder 成员，撤销旧会话与
  app password；保留论文和归档；不删除历史档案。
- 教师确认只写可配置 receive 目录，真实 watcher 路径/权限待统筹核验。

## 未通过/阻断项

- 真实认证后的 Nextcloud Web 文件页面未验证；本轮真实操作为 WebDAV 和归档脚本，
  `/login`/`/status.php` 可访问。
- 真实 DAV 的 `MANIFEST.json`/教师拒绝已测；中文/空格/`#` 的真实 DAV 字节核对该轮未
  加入集成脚本（参考服务测试覆盖），列为现场补测。
- 真实 groupfolders 高级 ACL 未启用；仅验证组级 write/read、无 delete/share。
- 真实 Keycloak 组同步、r8-admin 现场 Nextcloud admin 组、真实 watcher/NAS/历史论文
  均未在本地执行。
