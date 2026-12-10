# R41M 试点权限复核与交付要求

统筹从 `6f58085` 导出产品，再叠加 W2 `21b7466` 与 W3 `5d7acc7`、`dca56ec`。W5 固定版验收记录继续有效。W3 的独立到期 Runtime 与命名空间内 Pod 读取权限通过渲染检查。叠加版本的 Policy 原样响应仍驱动三种借卡场景各发一次 stop，范围外候选不会触发核验或 Coder 请求。

隔离 PostgreSQL 实际登记两个有可核验候选的账号。W2 的候选接口只返回测试账号，测试账号核验 200，另一账号核验 403。同一试点凭据请求共享 `/internal/v1/runtime/desired-state` 却得到 200 并读到另一账号。两个不同凭据只要同为 `runtime` 角色，就拿到同一份实例级候选列表。复跑记录在中央 `target/review-r41m.pzfRCTKb/`。

W3 报告中的第二账号 403 由测试服务器预设。统筹再用回环官方 Coder v2.38.7、新建 PostgreSQL 和两个合成成员实测。同一个专用成员 token 停自己的目标工作区返回 201，构建完成；停另一账号的未共享工作区返回 404，另一账号和基础工作区的 start build 保持不变。已通过的 scopes 为 `user:read,template:read,workspace:read,workspace:update,workspace:stop`，证据见 `real-coder-rbac.log`。真实试点尚无发行的 Coder 写凭据。现场仍运行原 Policy 与 Runtime，试点命名空间没有部署实例，GPU 预检显示两节点 Ready、共四张 T4 空闲。

## 发给 W2

沿用 `worker/w2-round6-auth-evidence`，起点 `21b7466`。给试点停止器一份仅能调用“到期候选”和“到期核验”的凭据，将其绑定一个测试 owner。共享 Policy 路径首选独立服务角色和服务端 owner 校验，试点模式缺 owner 时应拒绝凭据或拒绝启动。保留共享 Runtime 的原有权限和结果。若使用独立 Policy 实例，交代其独立数据库、仅有测试账号的数据边界，以及测试工作区准入和回收使用同一账本的接线。

在实际 HTTP handler 上验证双账号均有有效候选：试点凭据只列本账号、核验本人 200、核验其他 403，访问 `desired-state`、`active-pods`、`observations` 等普通 Runtime 路由被拒绝。用第二份共享 Runtime 凭据验证原功能。交可渲染的 Policy 部署、凭据引用和命令，附目标版本和日志路径。测试数据与凭据使用临时合成资源。

## 发给 W3

沿用 `worker/w3-round6-joint`，起点 `dca56ec`。现有独立 Runtime 和 Pod RBAC 可复用。对接 W2 的专用凭据及可渲染 Policy 服务配置。交一份可按现场 UUID 与镜像引用渲染的试点入口，记录测试账号、测试工作区、当前 build 和凭据所有者，明确授权创建、撤销以及没有凭据或目标身份不符时的失败行为。Coder 写凭据按上面的真实 Coder 复测配方由专用普通测试账号签发，限制生命周期。统筹已准备回环真实 Coder 凭据探针 `target/review-r41m.pzfRCTKb/real-coder-rbac.py`，无须重跑相同版本。实际部署时确认凭据 ID 对应该账号、范围外 stop 对一个可丢弃的测试对照工作区仍被拒绝，勿使用生产用户对象作为写入负例。

W3 可先准备 Coder 凭据及渲染，随后接 W2 的最终契约。两方提交的是可执行材料及输出，报告记录其路径。统筹核对两侧凭据和测试范围后，用同一测试账号启动基础单卡 A 与临时单卡 B，在 B 到期后采集 Coder stop build、A/B Pod 与逐卡归属。成功条件为只停 B、B 的 Pod 退出后归还一张 T4、A 的原 build 和 Pod 继续运行。W5 在现场执行后校对证据。
