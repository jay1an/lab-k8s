# W3：官方Coder隔离候选与真实连接操作包

读取 `/home/jay1an/coder/development/docs/coordination/workers/ROUND6.md` 与候选准备报告，从 **`coordination-round6-v1`** 使用独立`worker/w3-round6`。范围为Runtime模块/清单、主模板、`internal/coderaccess/`、新增`deploy/coder-candidate/`和`docs/reports/W3-R6.md`。不新开worker/代理；不改W1/W2/W4归属。

1. 准备固定官方Coder v2.38.7的独立候选定义，使用已有官方原始产物/固定chart与digest；不编译上游fork、不用旧bridge或旧custom image假充官方。不触碰`lab-coder-pilot`与另一个`lab-portal`，候选Coder优先`lab-coder-official`，Portal是W4的`lab-portal-candidate`；核对所有名字冲突及controller归属，旧Workspace/模板不会自动启动/接管。
2. 盘点实际对外发布方式，只读检查Service/网络和公开DNS/TLS，不假设已有Ingress controller（当前Ingress列表为空）。给出候选独立主站origin和app wildcard提议，明确端口、DNS、TLS/CA、Cookie、WebSocket、回跳与operator要执行的步骤；不改现网DNS/入口/系统证书，也不新增通配网络放行。
3. 真正接通provisioner运行包：W1交付helper/terraform/providers，模板external gate在受控环境能找到正确Linux amd64可执行文件，私有服务凭据只给provisioner，不进Workspace/可编辑参数/日志。所有实际工作负载仍依赖gate，消费可信namespace/Home/UID/GID/build/reservation/revision；CPU-only仍复用两台T4节点，不加GPU NoSchedule taint，不落控制节点，Scratch/Premium关闭。
4. Runtime/RBAC/webhook/TLS/NetworkPolicy/真实API endpoint egress离线渲染。沿用Policy内部服务/8100与角色最小权限，不因同一context可写就执行。对照现有management/compute/T4标签；控制、用户和已有operator的职责清楚，不接管现网身份/namespace。空quota仍显式0，未知对象保守占用，停止经确认释放，单写者/重启证据保持。
5. 给候选真实验收脚本/步骤：先新合成测试账号与持久Home，再CPU启动、未授权GPU拒绝、批准整卡、Pending/Running/停止退账、重启、跨用户/卷/网络拒绝；同时网页终端输入/缩放/重连、Jupyter内核WebSocket/保存/重启读回、浏览器VS Code、桌面VS Code官方交接、SSH与owner端口预览。每项写预期证据和失败停止条件，模拟与现场分开。
6. Coder PG恢复和旧工作区ID核验由W1/W2供输入；未完成前不能尝试旧用户启动。候选不是正式切流，回滚不删除PV/PVC/用户目录，不关闭准入，也不重启依赖emptyDir的旧Pod。

跑真正离线helm/kustomize/terraform fmt/validate与必要计划、配置/策略检查，计划使用mock providers/合成服务，不指向真实集群或provisioner；禁止apply或server dry-run。Secret/私钥仅引用/输入说明；暂未确定digest/URL要明确标未就绪，并让最终执行入口拒绝占位值，不把渲染成功当真实连接成功。

交`W3-R6.md`、完整候选资源清单/渲染器、输入输出与联合操作包/回滚；尽早给W2/W4同一origin/wildcard/helper路径表。统筹给共同ref再验证包的接口。root/宿主机/镜像导入/集群写/官方现场账号或工作区操作均不执行。
