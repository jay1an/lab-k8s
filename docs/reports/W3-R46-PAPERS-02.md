# W3 R46 第二轮 · 归档管理员角色与目录接口收口

## 提交与范围

| 项目 | 值 |
| --- | --- |
| 起点 | `3f93af87` |
| 源码提交 | `da11195b` |
| 报告 | `/home/jay1an/coder/worktrees/w3-round6-joint/docs/reports/W3-R46-PAPERS-02.md` |

仅修改：

- `deploy/coder-candidate/r45/thesis/lab_papers/lib/Identity/Directory.php`
- `deploy/coder-candidate/r45/thesis/lab_papers/lib/Identity/README.md`
- `deploy/coder-candidate/r45/thesis/lab_papers/tests/r46_identity/{run.py,test_identity.php,call-example.php}`

未修改其他 worker 文件、控制器、路由、模板、应用注册、集群、NAS、真实账号或生产数据。

## 1. 归档管理员默认拒绝

`Directory::isAdmin` 不再以 `lab-library-admins` 作为缺省管理员组。未设置
`lab_papers` 的 `admin_group` 时：

- `profile(...)['admin']` 为 `false`；
- `people`、`directoryPage`、`bindings`、`audit`、`assign`、`revoke`、
  `import`、`previewImport` 均拒绝；
- 只有公共资料库组、教师组或平台管理员组的用户没有归档管理权限；
- 显式配置受信组后生效，从该组移除成员后下一次调用即时失效。

建议中央为 r8-admin 创建专用组（例如 `lab-papers-admins`），加入 r8-admin，并配置：

```sh
occ config:app:set lab_papers admin_group --value=lab-papers-admins
```

不指定用户名、不使用 `lab-library-admins`、教师组或平台管理员组代管。若该组为
provider 派生的哈希组 ID，可将该哈希值配置为 `admin_group`。

## 2. directoryPage 与目录人员

新增：

```php
public function directoryPage(string $adminUid, int $limit = 50,
    string $cursor = '', string $query = ''): array
```

返回 `{items,total,nextCursor}`；每个 item 是平铺 profile 字段
`uid,name,login,named,student,teacher,admin,active` 加
`advisors:[{uid,name,login}]`，不再嵌套 `profile`。支持未绑定学生、教师选择、
同名区分、搜索和分页。`people(adminUid,limit,cursor,query,named)` 既有返回形状
保持兼容。

`profile.name` 在 display name 只是账号/登录名回退时为空字符串，绝不将 UID、
哈希 UID 或登录名当作人名；也不解析、猜测学号。`named` 继续标识姓名是否可作为
可信姓名（不存在、与 UID 相同、可自改、账号缺失/停用/查询异常均为 `false`）；
`directoryPage` 中 `named=false` 为待补标记，W2/W4 应显示待补而不是把 UID 当姓名。

## 3. 改派服务端校验

保留 `canReview` 与 `assign`，新增：

- `canAssignAdvisor(string $adminUid, string $studentUid, string $advisorUid): bool`
- 别名 `canReassign(...)`

只有当前绑定且仍为有效受信教师的候选才可通过；管理员不能把任意未绑定 UID
直接当作论文审核人。若需新增候选，先由管理员经过 `assign`/`import` 写入该学生
的师生关系并留下审计，再对具体论文使用 `canAssignAdvisor` 做改派校验。W2 的
`reassign` 处理器应按此校验，不能只比较 UID 或只看 `canReview` 的管理员旁路。
`assign` 仍支持多导师候选和原子改派，原有 `canReview` 的当前分配/自审/撤权
规则保持不变。

## 4. 登录名、UID 与姓名的前提

Nextcloud 34 对外只有 `IUser::getUID()` 一个账号键；`user_oidc` 由不可变的
provider + `sub` 映射到 Nextcloud UID，不把可变的 Keycloak `preferred_username`
当作身份键。当前 `profile.uid` 与 `login` 都取这个服务端 UID；如果以后需要不同
的登录名，必须从受信 OIDC 声明的适配层解析，不能从浏览器或字符串猜测。姓名只
取 Nextcloud 同步的 display name，不使用 UID/哈希/学号作为姓名。

生产配置前提：

- Keycloak 结构化填写 `lastName`（姓）、`firstName`（名）；中文完整名按姓在前、
  名在后生成（通常无空格）；其他语言通过显式 `name`/`nameOrder` 声明，不按字符
  形态猜顺序。
- `user_oidc` 将完整 `name` 同步到 Nextcloud display name，登录 UID 保持由
  provider+sub 映射；浏览器不提交真实姓名。
- 设置 `allow_user_to_change_display_name=false`，不赋予本地改名权限；这样
  `IUser::canChangeDisplayName()` 为 false，`named` 才能为 true。
- 缺少可信姓名时 `named=false`，允许草稿，正式送审前必须补齐；管理员可通过
  `people(..., named:false)` 或 `directoryPage` 的 `named` 字段发现待补记录。

## 5. 隔离测试

命令：

```sh
cd /home/jay1an/coder/worktrees/w3-round6-joint
bash deploy/coder-candidate/r45/thesis/lab_papers/tests/r46_identity/run.sh
```

测试脚本从中央 `target/review-r45.Q8MXYK2w/` 的 `php.sh` runtime 和 `prep.sh`
创建临时 Nextcloud 34 实例；从中央 `d8d6d7ca` 取基线 `lab_papers`，叠加本树
`lib/Identity`，使用临时本地用户/组/session；不连接真实 Keycloak、OIDC、NAS、
集群或生产数据，结束后清理临时实例。

实际结果（exit 0）：

```json
{"ok":true,"same_name":["s1","s2"],"named":true,"advisors_multi":2,"audit_preserved":true,"import_rollback":true,"reuse_login_isolated":true,"pagination_total":18}
```

覆盖本轮新增/回归：

- 无 `admin_group` 时拒绝；仅公共资料库组、仅教师组、仅平台管理员组均无归档
  管理能力；显式授予后生效、从组移除后即时失效。
- `directoryPage` 平铺形状、`nextCursor` 分页、未绑定学生、教师选择、同名账号
  消歧、 advisors 简表、姓名回退不把 UID 当人名。
- `canAssignAdvisor`/`canReassign` 对已绑定教师为真、对另一位教师针对当前学生
  的未绑定候选为假。
- 既有 `people` 形状、同名/改名历史快照、多导师、双角色、跨导师拒绝、撤权旧
  会话、管理员改派与审计、失效/停用关系、批量导入失败回滚、复用账号隔离仍通过。

PHP lint 通过；`git diff --check` 通过；工作树 clean。

## 6. 真实/模拟边界与剩余项

- 真实：Nextcloud 34 临时实例中的真实用户、组、session、文件锁和原子状态写入。
- 模拟：测试账号、姓名、组、角色和 OIDC 姓名同步；未连接真实 Keycloak/OIDC，
  未验证 `user_oidc` 实际 mapper、首次登录 epoch 或真实 r8-admin 的组 ID。
- 未覆盖：W2 HTTP `/directory`、`/assign`、`reassign` 的真实调用及 W4 页面；需
  W2 按本报告配置 `admin_group`、调用 `directoryPage` 与 `canAssignAdvisor`，
  再由统筹做固定版本联合验收。
- 仍不修改应用注册、控制器、路由、模板、数据库或生产配置；无数据库迁移，
  关系状态在数据目录私有文件区。

## 7. 回退

撤销源码提交 `da11195b` 及本报告提交即可恢复原有新文件状态；不会改论文/现有
控制器。若已产生隔离或现场关系状态，先备份
`<datadirectory>/lab_papers_identity/`；不要删除或覆盖 `lab_papers` 下已有提交、
接收批次或回执。禁用归档管理的即时办法是删除/清空 `lab_papers.admin_group`，
已有普通用户和教师关系数据保留。
