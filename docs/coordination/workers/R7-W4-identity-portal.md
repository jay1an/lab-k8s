# 原W4：R7中文身份入口与真实浏览器联调

本初稿已交付，统筹发现实际阻塞；当前仅执行[R7F-W4-proxy-browser.md](R7F-W4-proxy-browser.md)，保留原范围，已过部分不返工。

用户已选择独立身份服务+官方Coder OIDC，准备隔离候选。先读中央
`/home/jay1an/coder/development/docs/coordination/workers/ROUND7-IDENTITY-CANDIDATE.md`。
继续原W4分支/工作树，保全已完成工作，不新worker/代理/分支。对照中央已验收前端，
不要重放旧R5/R6修复；若有差异先列明，统筹合成，不reset丢改动。

范围为`web/lab-portal/`、`deploy/lab-portal-candidate/`自己的本机预览/脚本和`W4-R7.md`。
公开v1.1/v1.2 API和backend由W2负责，中央共同文件只读。W1/W3无新任务。

## 可先并行完成

1. 复用现有中文Portal/官方登录交接，未登录提供中文入口；不写收集用户名密码的Portal
   表单、不签会话、不自行处理OIDC code/state。登录页如由身份服务提供，中文配置输入
   交W2，不修改已有Keycloak。普通成员与Lab管理员视图仍据实际API，不能按Coder owner猜测。
2. 增加独立用户态本机预览，显式接收W2的handoff绝对路径，严格校验schema/version/expiry/
   synthetic/state及精确回环origins。端口取public_origin，默认4290，不能覆盖4190或杀占用者。
   拒绝外部目标、userinfo、畸形/未知来源，不能把任意请求参数变成代理目标。
3. 按ROUND7最长路径段转发：Portal静态、Policy公开API、其余官方Coder/API；内部路由
   明确拒绝，不接Policy内部listener，不把服务token注入浏览器请求。Cookie/CSRF保留实际
   官方语义；Location只在有明确依据时处理，不能放开外部回跳或伪造已登录响应。
4. 本机HTTP候选与正式发布分开，明确中文“回环身份候选，资源/存储/连接尚未接入”。
   复用review构建时也必须禁fixture，失败不自动造账号、GPU或工作区。生产HTTPS、公开来源
   校验、release溯源和禁fixture保持；不为本机HTTP放宽正式build或连接安全规则。

## 等W2真实后端就绪后再做

W2在自己的`target/identity-candidate/<id>/handoff.json`交接，凭据另放0600私有fixture文件。
先从其`docs/reports/W2-R7.md`取绝对路径或等用户/统筹提供。没有就绪文件时可以完成静态
边界实现和测试，但不得用mock/fake-cookie替代联调并声称通过，也不要自动消息催其他任务。

真实浏览器至少验证：匿名API拒绝→中文入口→五位合成密码在身份服务登录→安全返回Lab
深链接；官方users/me与Lab/me为fixture中的同UUID；刷新身份保持；第二个隔离浏览器身份
不串号；普通成员无管理员权限，Lab管理员视图独立正确；缺失/错误CSRF拒绝、正确CSRF在
本次库完成安全申请/取消操作。验证外部回跳不生效、internal不可达、后端故障不回fixture。
不要把HTTP请求脚本或jsdom称为真实浏览器，不移植协议实验对Secure cookie的窄放宽。

使用现有Node22/依赖与可用浏览器；若没有可执行浏览器明确报告环境缺口，先交可运行脚本，
不安装系统包/修改证书或申请root。截图展示中文入口与成功页，隐藏密码/私有信息。
服务端缺资源/存储时就显示未就绪，不宣称原生终端/Jupyter/VSCode连通。

## 交付

`docs/reports/W4-R7.md`写source_ref、handoff candidate_id、后端commit、前端公开模式、
实际路由/浏览器断言/截图路径、复现/停止命令和未执行项。运行受影响的类型/客户端/路由/
禁fixture检查，不重复无关44项历史或后端鉴权矩阵。产物、凭据、截图进忽略target不入Git。
可保留一份独立候选供用户与统筹看页面，交清进程归属和停止命令，不改4190。
root/集群写/已有Keycloak/真实账号库/网关/DNS/TLS/NFS/配额/部署切流一律不做。
