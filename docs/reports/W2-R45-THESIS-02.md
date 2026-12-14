# W2 R45 论文归档一致性、统一身份与 Nextcloud 实测（02）

源码提交：`9c45a2ba`。仅改 `deploy/coder-candidate/r45/thesis`；未 sudo、未访问现场凭据/
真实归档、未改中央或共享环境。

## 复跑结果

```bash
cd /home/jay1an/coder/worktrees/w2-round6-auth-evidence
python3 -B /home/jay1an/coder/development/scripts/review/r45/cloud-regression.py W2
# second PUT 201 archive 409 new files in first batch []  -> pass

cd deploy/coder-candidate/r45/thesis
python3 -B -m unittest -v test_workflow
# Ran 7 tests ... OK
```

## 归档一致性

- 教师确认后先冻结该次源文件列表与内容，在 watcher 不可见的 `.incoming-*` 目录完成
  快照、sha256 清单，再原子 rename 到 `archive-receive/<owner>/`。
- 状态 `QUEUED_FOR_WATCHER`，不是最终不可变归档。
- 首批完成后提交 b.pdf：第二次确认返回 409，第一批目录/清单不变（`new files []`）；
  同名不同内容 409 保留原件。
- 已交付（同快照重复确认）幂等 200；并发确认由锁串行，实测一 202 一 200。
- 复制/接收目录不可用时只留下隐藏临时目录或 503，重试成功；不会写最终归档。
- 接收根可配置；本测试使用模拟 watcher 目录，真实 watcher/路径待统筹核验。

## 真实 Nextcloud 34.0.6 + groupfolders 22.0.7

groupfolders v22.0.7 未在中央缓存中，使用上游 tag 下载 zip；Nextcloud/ PHP 使用中央
`target/review-r45.Q8MXYK2w` 缓存。可复跑：

```bash
cd deploy/coder-candidate/r45/thesis
curl -sL --limit-rate 5M https://api.github.com/repos/nextcloud/groupfolders/zipball/v22.0.7 \
  -o /tmp/groupfolders-22.0.7.zip
QA=/home/jay1an/coder/development/target/review-r45.Q8MXYK2w \
GF_ZIP=/tmp/groupfolders-22.0.7.zip bash run-nextcloud-integration.sh
# R45 Nextcloud integration PASS: 34.0.6 + groupfolders 22.0.7, WebDAV/isolated archive
```

隔离实例实际结果：

- 两学生各自 groupfolder `thesis-s1`/`thesis-s2`，只加入自己的组；
- s1 PROPFIND 根只有 `thesis-s1`；s2 直接读 s1 文件 404；
- teacher 读取 s1/s2 文件均 200；无 admin 组的 platform 用户根目录无 thesis；
- 学生 DELETE 403；teacher DELETE 403（只读）；groupfolders 权限为 write（无 delete/share）
  和 teacher read；
- 实际 WebDAV PUT/PROPFIND/GET 由最终集成脚本执行；真实教师确认通过
  `nextcloud_thesis.py` 经 WebDAV 读取 groupfolder 并原子写 `archive-receive`：
  `queued_for_watcher` → 重复 `duplicate` → 追加 b.pdf 后 `conflict`，首批不变。
- 未以自建 DAV 替代此次结果：该轮使用真实 Nextcloud `/remote.php/dav/files/`。

## 身份/权限

- 以 issuer+subject 为不可变键；不按 username/email 自动绑定旧资料。
- `/lab-students` 是学生资格，`/lab-teachers` 是教师资格；两者之外不获得论文访问。
- 资料管理、Nextcloud 站点 admin、Lab Policy 管理员互相独立；`/lab-platform-admins`
  不映射，只有显式 `/lab-teachers` 才有教师权限。`r8-admin` 需要显式三组；
  `r45-teacher` 仅教师组，不含计算资源/管理员。
- 引用中央 `scripts/operations/nextcloud-pilot.py`、`nextcloud-r22.py`、`nextcloud-roles.py`
  的精确 subject 操作作为现场开通/改组/撤权入口；本仓库参考服务用当前组每次请求判定，
  撤销后旧网页 token 和 app-password token 都 403。
- Keycloak 实际成员同步未在本机实例执行；现场须按 subject 核对后再改
  `/lab-students`/`/lab-teachers`，并显式移除 Nextcloud 本地组/会话。

## 部署与回退

- 创建：每学生独立 group + groupfolder，本人组 write（无 delete/share），教师组 read；
  不加入其他学生组，不复用旧公共共享目录，不授予平台管理员。
- 撤销：移除 Keycloak 学生/教师组；移除对应 Nextcloud 本地组/groupfolder 成员；撤销旧
  会话与 app password；论文文件与最终归档保留。
- 教师确认仅写独立 receive 目录，旧归档 watcher/不可变档案不改写。
- 回退：停止使用新 groupfolder、恢复组映射；不删除历史论文/归档；公共库不受影响。

## 未完成/现场待验

- 未验证真实认证后的 Nextcloud Web 文件页面（本轮实际文件操作走 WebDAV；`/login` 页面
  和 `/status.php` 可访问）；真实 OIDC 用户与 Keycloak 组同步未在本机集成实例执行。
- 未验证真实 groupfolders 服务端 ACL 的高级 ACL（仅使用组级 write/read、无 delete/share），
  未接现场 NAS/历史论文/真实 watcher。
- 未验证 r8-admin 的现场 Nextcloud admin 本地组；需按统筹操作单独授予并核对。
