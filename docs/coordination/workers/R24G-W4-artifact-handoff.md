# 原 W4：中文共享组件与可直接使用的交付物收口

继续原分支，在0de9e00后修；无需新worker。Portal主题与交互已接收，勿重做Portal或旧矩阵。
中央已合794b1f4/0fd1662，实际主题对比度14.64/15.23、R23七项及本轮14项页面回归通过。
Runtime/Portal两个发布镜像由统筹准备，你本轮只补Coder中文和资产/截图交付，不操作现网。

1. 当前全部DynamicParameter-*.js.map仍显示共享组件
   `src/modules/workspaces/DynamicParameter/DynamicParameter.tsx` 的可见“Immutable”“URL Autofill”。
   补丁需在这些实际UI节点中文化，如“创建后固定”“可从链接预填”；保mutable/type/name/API值。
   核查详情页真正的Start/Update/Restart按钮和确认文案，不只翻tooltip或列表按钮。
   不扩到设置/审计，不全局替换用户文本或代码；剩余英文按实际页面列明。
2. 交**全新干净输出目录**，如你工作树的target/coder-portal-nav-r24g/：
   `index.html`、`assets/`、`overlay-map.json`、简短BUILD.md（固定官方版本+补丁次序/命令）。
   现在旧目录有3个index入口/多轮CreateWorkspace和DynamicParameter chunk，且仓库map仍指向
   `index-Cs7s5Jlh.js`旧导航构建，不能据此确保加载最新中文。提供本次构建的真实index引用，
   map旧固定入口→本次真实入口，所有引用可找到；无需SHA遍历/新封装框架。
   报告给绝对路径，别混旧资产再让统筹猜新入口。不改官方HTML/API/WS/认证路由。
3. 报告写的target/review-round24f三张截图，在worker工作树、中央development和上级coder
   三个target根都不存在。若图片在另一台机器，请复制到共享服务器的明确绝对路径，例如
   `/home/jay1an/coder/target/review-round24g/{overview,workspaces,workspaces-narrow}.png`。
   若实际没生成/没保存，就更正“已截图”的表述，给可用预览命令并如实标未做，不能虚报。
   不为此下载大套浏览器；现有Edge CDP可用才用。图片必须是真实候选、演示数据标识保留。

小范围中文/构建检查与本次资产引用检查后即交 `docs/reports/W4-R24G.md`。
不再改Portal版式/配色、不重跑全检查/旧矩阵，不用旧4190、不sudo/SSH/真实账号/集群/部署。
统筹负责最终Root安装、旧资产兼容、两镜像发布及实际站点验收，你无现场写权限。
