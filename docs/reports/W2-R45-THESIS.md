# W2 R45：统一身份与毕业论文权限

交付提交 `7f5bd6cd`。仅在 `deploy/coder-candidate/r45/thesis` 实现隔离参考流程与测试，
未操作真实 Keycloak/Nextcloud/归档服务、未读取个人资料。

## 身份与组衔接

- 账号以 Keycloak issuer + subject（Coder UUID）为不可变键；username/email 只作显示与
  核对，绝不按同名自动绑定旧资料或旧账号。
- 普通成员只有加入 `/lab-students` 才获得学生资格；教师为 `/lab-teachers`。
- `r22b` 一类遗漏通过精确 UUID 核对后补 `/lab-students`，已存在幂等；移除时同步移除
  Nextcloud 本地组并撤销旧会话/应用密码，不删除个人文件。
- `r8-admin` 的教师/资料管理/站点管理分别显式授予：
  `/lab-teachers`、`/lab-library-admins`、Nextcloud `admin`；不能由平台管理员身份推断。
- `r45-teacher` 仅 `/lab-teachers`；`/lab-platform-admins` 永不自动成为教师或网盘管理员。
- 现场 r22a/r22b、r45-teacher、r8-admin 的实际组由统筹按其操作记录核对。

## 论文流程

隔离 reference server（`workflow.py`）提供真实 HTTP 网页和 WebDAV：

- 学生仅见 `theses/<own-id>/`，可 PUT 本人文件、GET/PROPFIND 本人；
- 学生不能列出/读取/写入他人目录，不能 DELETE/MOVE/COPY/MKCOL/共享；
- 同名不同内容返回 409 并保留原件；
- 教师看到全部待归档项，只有教师 `POST /teacher/<owner>/archive` 才确认归档；
- 教师确认后复制到独立 `archive-receive/<owner>/`，写 MANIFEST 和
  `READY_FOR_WATCHER`，不直接写最终不可变归档；
- 重复确认相同内容幂等，接收目录冲突保留原件；接收不可用时 503 可重试；
- 角色每次请求从当前组解析，撤销后旧网页 token 和 app-password token 立即 403。

## Nextcloud groupfolders 映射

`groupfolders-plan.json`：

- 每个学生一个 Nextcloud group `thesis-<student-uuid>`，只含本人；
- 每个学生一个 groupfolder `thesis-<student-uuid>`，本人组 write（不含 delete/share），
  `/lab-teachers` 只读；
- 不把学生加入他人组；平台管理员不映射；旧公共共享目录不授予论文权限；
- 站点管理员需显式 Nextcloud admin；资料管理员组不等于教师组；
- 真实 groupfolders 22.0.7 的 OCC 创建/授权由统筹按现场 NTFS/NAS 布局执行，本提交仅
  给出精确权限契约和隔离验证。

## 验证

```bash
cd deploy/coder-candidate/r45/thesis
python3 -m unittest -v test_workflow
# Ran 3 tests ... OK
```

覆盖：两个学生隔离、WebDAV PUT/GET/PROPFIND、DELETE 403、教师列表、平台管理员拒绝、
学生自行归档 403、教师归档队列、重复归档、失败重试、撤销后旧会话/app password 403。

## 旧归档与回退

- 旧最终归档不改写、不删除；教师确认只写 receive 暂存，watcher 负责后续不可变归档；
- 回退：移除学生 thesis 组/组文件夹成员和 Keycloak 组，撤销 Nextcloud 会话/app password；
  保留论文文件和最终归档；
- 未对接真实 watcher；等待统筹现场盘点确认暂存路径/权限后再联调。

## 未执行

未启动真实 Nextcloud/groupfolders/Watcher，未改任何现场账号、组、Vault、归档或 NAS。
