# R24G 已上线，进入用户页面验收

2026-11-27。用户终端完成联合入口步骤，`host_updated=true/imported=true/count=2`。
统筹随后执行 `operator/ui_release_r24.py publish`，Runtime 与 Portal 均 rollout 成功，
各一个新副本可用；官方 Coder 后端仍为 v2.38.7+2a7bf82。

## 现场检查

- 新门户 `/lab/`、实际引用 JS/CSS 和 production metadata 通过 HTTPS 检查，
  与准备包一致，fixture=false、dirty=false。
- Coder 两个固定入口实际返回新中文构建；实际 DynamicParameter 共享 chunk 包含
  “创建后固定”“可从链接预填”。候选入口已切换至 lab-candidate-ui-r24。
- 匿名 `/me` 401；两名测试成员重新走正常 HTTPS OIDC，Coder/Policy UUID 和角色一致。
  测试只退出自己的新会话，不注销用户的现有会话。
- r22a 的 r22-home-a1/a2 都 running/connected，各 1 vCPU/2 GiB。
  连接 API 返回网页终端/浏览器 VS Code ready、SSH instruction；JupyterLab 仍未配置，
  桌面 VS Code 和端口预览仍是官方转交入口，本轮未冒充实际工具实连测试。
- r22b 的工作区保持 stopped。两人个人盘 READY，Longhorn 实际配置容量分别 1/2 GiB。
- 全部 20 份 PVC UID/spec 与两个运行工作区 Pod UID 保持，未重启、停止或重建用户工作区，
  未改个人文件、预算或 Policy 配置。
- 成员实读活动模板仍为 e283bcd3-5c8e-4445-bac7-a6ee7b1b9101，五个中文参数，
  无 scratch_gib。已在上轮激活，本轮没有重复导入/切换模板。
- 本轮没有提交备份或更改自动设置。r22a 最新整盘快照已 READY：快照
  2026-11-27T05:26:03Z，完成 05:26:36Z（新加坡 13:26:36）；实际设置仍
  enabled=true/frequency=manual，不以此声称周期备份已验收。

## 用户页面与剩余边界

请在门户和 Coder 页面强制刷新，验收新版深色门户与常用界面中文。三张候选截图已在上轮
实际查看，但本轮没有生产浏览器自动化，不把 HTTPS 静态资产验证当作生产视觉截图验证。
部分设置/审计/确认框仍有英文。

两个正在使用的工作区继续旧 e443 模板，因此显示“有新版本可选”，个人盘用量仍为
unavailable/null；`/me/home` 分别约 0.098/0.058 秒。新指标须用户择时明确允许其中一个
工作区更新模板并重启后首验，本轮未执行。新 Runtime 的初始化 workingDir 修订已上线；
不为验收重建现有 Home 或重复修复 dev。所有 worker 无新任务。

证据：`target/prepare-ui-r24/checks/{host-updated,published}.json`、
`evidence/{public-live,member-live,complete}.json`。
`.kube/`、未提交 W5 报告及旧兼容路由保持。
