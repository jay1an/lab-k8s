# 原 W3 R27：为已批准的新环境接入 Jupyter 网页入口

沿用原W3工作树/分支，不新worker。中央当前0ad13aa；你的R26H已合流和发布，不重做目录锁、
网络、镜像、NAS或Runtime。只改受控模板、必要的模板变量/样例和定向测试。

实际状态：模板68050cc3…，活动version793165ff-3608-4b4d-84b0-d56644bdb93b；
新环境ID **cpu-dev-diagnostics-r26**（不要再用含点的2026.11建议ID），固定9dac…镜像。
两节点已导入。新工作区blush-mollusk-13/bed3deb4…已由用户创建，运行于t4-02，Agent connected、
VSCode healthy。镜像确有/opt/jupyterlab/bin/python，但现网enable_jupyterlab=false，故未配置入口。
旧环境cpu-vscode-web-v4-145-2/8b4e…只有VSCode；不能无条件给它显示Jupyter。

实现最小的**受控环境能力判定**：新环境启用Jupyter script/app，旧环境不启用；配置只由管理员
提供，不新增用户可填image/path/namespace/权限开关。保留现有全局开关的兼容语义，如需增加
可选配置，给统筹准确变量名和值以及缺省行为。保持五个中文参数、已固定环境ID/镜像、Home
挂载与UID、资源/准入/停止释放逻辑。不得重指旧ID或自动更新工作区。

复用现有Jupyter启动与Coder app逻辑：127.0.0.1:18888、owner-only、正确的Coder路径base_url、
同路径/api/status健康检查；根只读、普通UID、可写Home/tmp，不加权限、不运行时pip下载。
新环境中实际启动Jupyter并验证健康/页面路径；可用自有rootless回环与合成Home、UID31011/12，
不得访问现有用户卷/账号/集群。两个env分别验证有/无Jupyter script/app，VSCode保持。
只跑改动相关Terraform/脚本目标，不重跑旧NAS/身份/网络矩阵或SHA审计，不重建镜像。

交小提交、源码tar和docs/reports/W3-R27.md，说明统筹发布输入与已测/未测。
不SSH/真实Secret/API/集群/节点导入，不启动、停止、升级blush或其它用户工作区。
新模板发布后，已有工作区要用户择时更新才能获得新增app，不伪造即时入口。
本任务与原W4文案修订可同时发，无先后依赖；W1/W2/W5暂无新任务。
