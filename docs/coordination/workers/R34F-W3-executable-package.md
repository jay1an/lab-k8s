# 原 W3 R34F：接真实 W2 并完成原 operator 包

沿用原会话/分支，接dfb3306/5ae7ff7。读中央 `docs/reports/COORDINATOR-R34-REVIEW.md`。7份白名单计划/fixture复制已通过，不重写它们；GPU配置已接受，无GPU实现任务。

W2现已有fea4039/0aa2959、`contracts/r34/HANDOFF.md`，命令 `plan/status/begin/switch/abort`，真实状态COPYING/SWITCHED/CANCELLED、嵌套target；你的stub预设另一套字段/状态。中央实际编译W2 CLI后将status输出交adapter，exit2（缺workspace_id/home_claim/writes_blocked/epoch），证据 `target/review-r34-migration/review.json`。现在先消费真实接口，最终同步W2 R34F小修，不再以“W2尚未交”作为完成边界。

继续交原要求的**可执行、默认检查的operator包**，而非README步骤/小fixture就停：

- 独立完成受保护主机只读收集入口，给一条准确的终端命令，输出源Home文件/类型/属主/模式/大小汇总、旧导出/备份/兼容服务必要信息，不读内容/凭据/私钥，不假设目录为空，不由worker执行。
- 渲染真实100GiB Longhorn RWX过渡claim、Retain PV交接和必要精确Quota；目标创建→复制/真实读回→canonical交接→W2 switch→Runtime真实上报READY的顺序可执行/可续接，缺输入停止。README中的transition count/1Gi不能代替100GiB计划，不硬编码不正确临时额度。
- 交真正的复制/交接阶段入口，保UID/GID/隐藏文件/链接/模式，按阶段留检查点；失败保源。不要将fixture的shutil.copytree当作能处理实际UID/GID/ACL的生产复制。重跑成功阶段须识别已有证据，不能永远“target已存在所以退出”而无续接路线。
- begin gate生效需已部署含门控的Policy；W2本轮修switch正常任务，最终接实际入口。中止后必须先验证旧PVC实际绑定恢复再开放写，不能仅改DB READY冒充回退成功。
- 旧member/7试验/旧备份→NAS独立目录/最后兼容service退役按原白名单交实际计划和命令，依赖未满足明确拒绝。破坏性阶段核对fresh UID、claimRef和消费者，保护r8-admin/r22a/r22b；不只匹配PV名字，不全删namespace或替换私网排除。

可与W2同步开始独立包工作，最终接其修订CLI。小fixture实际跑复制/读回、保数据中断续接、Retain预绑定及错误owner/未准备输入拒绝；实际W2输出必须跑过adapter，不以stub代替。W5等完整候选，不要求你现在执行真实存储。

无root/sudo、含只读的kubectl、真实库/Secret/账号/NAS/用户文件/部署/导入，不新worker/自动消息/下载/全SHA/旧矩阵。只读受保护现场事实由统筹+用户提供；确实缺哪一项就交最小收集入口，仍持续完成不依赖它的包。报告 `docs/reports/W3-R34F.md`，本地提交不push。
