# R38 · 中央合流与修订交接

中央审查版本 `6b00be4`，合流前 `647f902`。已按提交摘入 W2 `58f0108/cc79b67`、W3 `8035ad5/72f3958`、W4 `d140744/40fdf68/6f57cc9/e3c8b0d`，保留原提交来源。池卡片测试冲突按 R38 文案解决，保留 CPU 入口和租期回归，去掉重复用例。

## 统筹验证

| 范围 | 结果 |
| --- | --- |
| 门户 | 中央 `npm run check` 通过，131 项通过、17 项现场联调跳过，生产包构建成功 |
| 权限 | 回环独立 PostgreSQL，R38 申请/审批、R37 旧型号授权、最后一张卡并发等目标用例 5/5 |
| 模板 | 缓存 provider 离线初始化、`terraform validate`、R38 Terraform 测试 5/5。顶层 `pilot.tfvars` 仍需格式修订 |
| 创建页 | 独立补三项检查均失败。可用的整卡 T4 被禁选，已发布的 CPU-only 环境仍可选，创建链接回到 `/templates` 列表 |
| 模板封装 | 解包比较三个 tar，文件路径和各文件内容完全相同，三个归档都带同一份顶层 `pilot.tfvars` |

日志与页面检查源码位于 `target/review-r38-coordinator/`。源码还有两处交付缺口。其一，等级授权用空 `gpu_type_id` 推断，迁移 `0010_gpu_type.sql` 已给历史无型号授权写过同样的值。其二，CPU profile 使用空的试点名单，而 `pilot_owner_guard` 同样检查普通 CPU 启动。现行 CPU 发布版本未涉及此检查。W5 完整创建链等修订合流后再验收，当前版本用于复现。

## 发给 W2、W3、W4 的共同要求

在原工作树，以 `6b00be4` 和本报告为复现基线。W2、W3、W4 可同时修订，各自交本地提交和定向测试结果。W2 与 W3 先对齐同一份环境和模板参数样例，W4 用这份样例接通。环境版本 UUID、Coder 环境参数值与镜像引用是三个字段。沿用现有缓存与 R37 两账号 GPU 试点边界，真实发布和账号改动由统筹执行。

### W2 · 授权来源与创建选项目录

- 原工作树 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence`。先给 W3/W4 一份基于实际 API shape 的样例，包含等级、已注册型号、已批准兼容的环境版本、模板引用及 Coder 环境参数值。优先复用环境目录和现有池、模板登记。对同一镜像版本使用多个等级模板的场景给出明确映射。
- 用持久化的明确范围区分本轮等级授权、已有按型号授权和已有无型号授权。旧记录保留原范围和清理路径。新申请的 CPU/RAM 由创建交给账号额度，申请入口不需要客户端填固定资源。服务端校验等级与单卡，上限仍由审批决定。API 说明当前到期会拒绝后续启动，记录中仍运行的工作区继续走正常停止释放。
- 汇总硬件范围沿用可调度、已验证整卡与新鲜观测，未知/部分覆盖与已核实 0 区分，登记但当前不可调度的型号不计入可用量。复测空池、陈旧观测、旧授权范围、新授权 CPU/RAM 上限以及当前 R38 申请与 R37 回收。交接口与迁移、测试和提交号，更新 `docs/reports/W2-R38.md`。

### W3 · 真正可分别导入的模板包

- 原工作树 `/home/jay1an/coder/worktrees/w3-round6-joint`。修复 `deploy/candidate-artifacts/r38-gpu-tiers/build_packages.py`，三个导入产物应各自携带可确认生效的 profile。提供模板名/slug、导入方式、活动环境参数键值、等级和允许型号的对应表，交给 W2/W4。说明如何在官方 Coder 2.38.7 验证预填。复用 `cpu`、`memory`、`gpu_type_id`、`environment` 等实际参数名。[Coder 预填文档](https://coder.com/docs/templates/extending-templates/parameters/#autofill-parameters-from-a-url)
- CPU profile 继续走 CPU 现有发布策略，GPU 试点名单仅作用于 GPU 模板的启动。明确区分高级池无硬件的实际输入与合成测试，当前不可启动的高级 profile 也要用实际入口验证关闭。标准 GPU 映射继续使用实测 T4、GPU RuntimeClass 和已批准镜像。核对个人盘、NAS 只读挂载和停止行为。
- 加包级检查，分别验证三个归档的生效输入。复测普通 CPU 成员、两个 GPU 型号的合成选择、空高级池和格式检查，交提交和 `docs/reports/W3-R38.md`。

### W4 · 从门户带参数进入 Coder 创建表单

- 原工作树 `/home/jay1an/coder/worktrees/w4-round6-joint`。修复 `WorkspaceCreatePage.tsx` 中整卡条件方向，只有合格且有容量的型号可选。显示长期资格或有效临时授权的正确状态，统一创建按钮与授权计算。选择型号后只展示后端登记兼容的环境，切换型号或池时清理已失效的选择。
- 用 W2/W3 的样例接通具体 `/templates/<slug>/workspace` 创建表单，传入当前环境对应的 Coder 参数键值和 GPU 型号。确认 CPU/RAM 保留为账号额度内的创建参数，并明确显示剩余值或未知。审批页输出等级、时长和卡数即可。已具长期权限的用户走直接创建，避免出现会返回 `approval_not_required` 的重复申请动作。
- 用真实选择控件行为验收可用 T4 能选、满卡/未知不可选、CPU-only 环境不出现、无授权不能继续、直接资格能继续、跳转接收参数。统筹的三条失败测试可从 `target/review-r38-coordinator/portal-probe.test.tsx` 取用，应用自己的合约更新样例。复测申请错误处理和 CPU 入口，交提交和 `docs/reports/W4-R38.md`。

## W5

待修订合流，由统筹发固定验收提交。以三份可导入模板和同一套隔离配置实际走申请 → 审批 → 选型号和镜像 → Coder 构建 → 停止回收，同时核对已有 CPU 入口以及无授权、无卡、未知。通过层和实卡待验分别记录。
