# W3 R46 · 统一姓名、导师绑定与归档授权

## 提交与范围

| 项目 | 值 |
| --- | --- |
| 源码提交 | `1ddd4b46` |
| 工作树 | `/home/jay1an/coder/worktrees/w3-round6-joint` |
| 起点 | `7034a309` |
| 报告 | `/home/jay1an/coder/worktrees/w3-round6-joint/docs/reports/W3-R46-PAPERS.md` |

只新增：

- `deploy/coder-candidate/r45/thesis/lab_papers/lib/Identity/`
  - `Directory.php`
  - `IdentityException.php`
  - `README.md`
- `deploy/coder-candidate/r45/thesis/lab_papers/tests/r46_identity/`
  - `run.sh`、`run.py`、`test_identity.php`
  - `call-example.php`、`README.md`

未修改中央或应用控制器、路由、模板、应用注册、Keycloak、集群、NAS、现网数据。

## 实现

`OCA\LabPapers\Identity\Directory` 可由 Nextcloud 容器按类型注入，提供
`profile`、`advisors`、`canReview`、`assign`；另提供管理员维护接口
`people`、`bindings`、`audit`、`revoke`、`previewImport`、`import`。

- `profile` 只读取服务端 Nextcloud 账号与受信组，返回
  `{uid,name,login,named,student,teacher,admin,active}`；无请求姓名参数。
- `advisors` 只返回当前、有效、仍在该学生绑定中的教师；本人、归档管理员、
  已分配教师可读，无关成员返回空。
- `canReview` 禁止自审、跨导师、缺导师参数、停用账号、被撤销教师组、
  失效绑定和查询异常；归档管理员按独立受信组授权，不因平台管理员组自动获得。
- `assign` 支持同一学生多个导师；原子保存并在同一事务写入审计；管理员改派
  记录操作者、时间、理由、前后姓名快照。
- `revoke` 支持撤销单个关系；`import`/`previewImport` 支持多学生批量导入，
  任一行失效、重复导师、重复学生、停用账号或不存在的账号会使整批零写入。
- 管理员查询分页（`limit` + opaque `nextCursor`）；`people(..., named=false)`
  可发现缺姓名或不可信姓名的待补记录。
- `bindings` 返回当前关系；`audit` 返回倒序、不可改写的审计记录。
- 私有状态位于 `<datadirectory>/lab_papers_identity/`（目录 `0700`，文件
  `0600`），加锁、临时文件、原子 rename；损坏/符号链接/读取失败默认拒绝。
- 无数据库迁移；如 W2 以后改用 PostgreSQL，应自行在 W2 的迁移目录实现同等
  注入接口，不覆盖现有文件状态。
- 关系记录保存稳定 UID、姓名快照；审计记录不再被同步改名覆盖。绑定还记录
  Nextcloud 首次登录 epoch，账号被删除后在相同 UID/登录名重建时，旧关系不继承。

### 姓名、Keycloak 与 OIDC 建议

- Keycloak 使用结构化 `lastName`（姓）和 `firstName`（名），OIDC 映射到
  `family_name`/`given_name`；中文完整名按**姓在前、名在后**生成（通常无空格），
  不要从 `preferred_username`、邮箱、UID 或字符串形态猜真实姓名。不同语言/
  非中文账号使用显式 `name`/`nameOrder` claim，不用字符串猜测顺序。
- `user_oidc` 登录同步 `name` 到 Nextcloud display name；登录 UID 由 issuer/sub
  映射保持稳定。禁用用户的 display name 自改
 （`allow_user_to_change_display_name=false`，并禁止本地覆盖）。
- `named=true` 需要 display name 非空、不是登录名回退，且
  `IUser::canChangeDisplayName() === false`。缺失、可自改、账号缺失/停用或查询
  失败时 `named=false`；允许草稿，正式送审前由 W2 阻止并要求管理员补齐。
- 同名不代表同一人：返回 uid/login，界面必须显示消歧信息。管理员人员查询
  默认只返回受控 profile，`advisors` 不向无关人员返回关系。
- 新生批量建档：先在 Keycloak/受信 IdP 建账号及受信组，由 `user_oidc` 首次
  登录生成稳定 Nextcloud UID 并同步姓名；管理员先 `previewImport`，再
  `import` 关系。测试不连接真实 Keycloak，生产名同步需现场 OIDC 验证。

## 测试

运行：

```sh
cd /home/jay1an/coder/worktrees/w3-round6-joint
bash deploy/coder-candidate/r45/thesis/lab_papers/tests/r46_identity/run.sh
```

`run.sh` 检查中央 `target/review-r45.Q8MXYK2w/` 由 `php.sh` 准备的 PHP runtime，
使用 `prep.sh` 创建自有临时 Nextcloud，加载 W3 `lib/Identity` 和临时用户/组/
会话，再执行 `test_identity.php`；结束后清理临时实例。测试没有写入中央源码、
真实账号、NAS、集群或旧档。

实际输出：

```json
{"ok":true,"same_name":["s1","s2"],"named":true,"advisors_multi":2,"audit_preserved":true,"import_rollback":true,"reuse_login_isolated":true,"pagination_total":15}
```

覆盖：同名、改名后的旧审计快照、复用登录名/UID 重建、多个导师、双角色、
自审拒绝、跨导师拒绝、已分配/未分配教师、撤权后的旧会话、管理员改派与
前后差异、分页人员/绑定/审计、停用/缺组/缺姓名、批量导入失败回滚和管理员/
会话/理由拒绝。PHP lint 通过；`git diff --check` 通过，提交后工作树 clean。

## 接口差异与合流依赖

- 共享契约规定的四个方法均已提供。额外方法用于管理员人员/绑定分页、撤销、
  审计和批量导入。
- `advisors` 在会话存在时限制为本人、归档管理员或当前分配教师；无会话的服务
  调用只用于受控服务端场景。
- `canReview` 对配置的归档管理员独立放行；普通教师必须满足当前分配和有效关系。
- W2 需要按实际 Nextcloud 组 ID 配置 `lab_papers` 的 `student_group`、
  `teacher_group`、`admin_group`（默认学生/教师为
  `sha256(provider_id_0_/lab-students|lab-teachers)`，管理员默认
  `lab-library-admins`）；`admin_group` 不应指向任意平台管理员组。
- 所有管理员写操作要求受信管理员组；当会话存在时要求传入 actor 与当前会话 UID
  一致。W2 必须从 Nextcloud 会话取 actor，并继续做对象/revision 范围和 CSRF 检查。
- W2/W4 不得把 `name` 当身份唯一键；使用 uid/login 和 `named` 展示待补/消歧。
- 本提交不修改 W2 的 HTTP 接口、W4 的界面或 W1 的归档；合流后由统筹固定版本
  做真实 Nextcloud 用户/组与 OIDC 联动验收。

## 未覆盖与待验

- 测试使用临时 Nextcloud 本地账号模拟 OIDC display name；未连接真实 Keycloak，
  未验证 `user_oidc` 的实际 `name` mapper、登录 UID 和首次登录时间行为。
- 首次登录 epoch 为 0（未登录账号）时无法完全区分同名 UID 重建；生产 OIDC 账号
  应在首次登录后形成有效的稳定 epoch，仍需现场核验。
- 未验证真实归档管理员组在 r8-admin 上的成员关系、真实数据库或 NAS 挂载；未运行
  W2 HTTP、W4 页面或真实论文档案迁移。
- 私有状态目录的实际备份、权限和就地恢复需统筹在隔离/试验实例验证。

## 回退

该增量只有新文件，回退只需撤销源码提交 `1ddd4b46` 及报告提交；不会改现有控制器、
路由、模板或论文文件。若已写入私有关系状态，回退前备份
`<datadirectory>/lab_papers_identity/`，回退后按 W2 发布策略决定是否保留；不要删除
或覆盖 `lab_papers` 下已有提交、接收批次或回执。
