# R12W4：三项界面修订已上线验收

W4两个提交已合为 `5ccee75`/`fe22521`。无GPU按钮专项8项、类型/正确正式构建、固定源码补丁dry-run通过；真实后端配新静态资源10项通过。

Portal小修已实际更新。用户终端完成gateway静态资源接入，统筹用实际HTTPS读取确认入口内容正确，再用真实浏览器完成10项检查：桌面/手机返回门户与AI入口隐藏、点击返回、三种聊天直达路径跳回工作区、控制节点不显示逐卡展开、真实OIDC及完整退出。没有请求拦截或TLS绕过，截图已目视核对。

实际接入选择原Caddy的静态资源路由，未采用W4 Node代理；本机真实Caddy9项（含原API/Cookie/CSRF与WebSocket字节通路）通过。源README的patch命令修正为 `-p1`，并标明Node代理不作为生产接入。官方Go/HTML/API/权限/许可证/工作区Agent代码保留。实际PTY/IDE仍无工作区可验，本次没有声称已实连。

**W4本轮关闭。** 当前Portal1/1、GPU采集2/2；W1实卡持续采集此前已验收，W2已关闭、W3暂停，不新开worker，不重做旧矩阵/整包SHA。

当前gateway release、证据和正确回退顺序见[执行记录](../coordination/executed/R12W4/README.md)。用户在Coder工作区页强制刷新一次即可看到新导航，避免沿用已缓存的旧入口文件。
