# W4：中文候选Portal与同源发布输入

先读 `/home/jay1an/coder/development/docs/coordination/workers/ROUND6.md`、R5J统筹报告及`docs/coordination/PORTAL-REVIEW-R5.md`，从 **`coordination-round6-v1`** 使用独立`worker/w4-round6`。范围 `web/lab-portal/`、新增`deploy/lab-portal-candidate/`及`docs/reports/W4-R6.md`，不新开worker/代理，不改其他模块。

1. 完成已记录的中文/环境小修：live只是通过HTTP访问后台，不等于“正式环境”；页脚改准确连接/环境状态，评审横幅明确账号、资源和工作区数据性质；`allocatable`改“可分配容量”。“连接服务在线”和每工具独立健康保持，所有新表单/提示/无障碍文案中文，不重做框架/布局。
2. 准备可重建正式静态发布包/容器定义：固定依赖、dist与文件hash/source ref/构建公开配置，非root静态服务、只读根、健康检查、缓存规则。候选namespace是**lab-portal-candidate**，已有lab-portal/Keycloak是另一套服务，不能覆盖。镜像未构建就明确未构建，不伪造digest，不用宿主Docker/containerd socket。
3. 与W2/W3统一公开origin/app wildcard/端口、`/lab/`、API最长前缀路由与登录交接：`/api/v2/lab/platform/**`只给Policy，其他官方Coder API/PTY/原生页面仍到官方Coder，内部`/internal/**`不能暴露。部署网关方式由W3确认现有环境后接线，先给你的路径/服务/端口表，不擅自改系统网关、DNS、证书。
4. 生产候选不能包含开发网关的`token=member/admin/advanced`角色登录；测试数据、自动Cookie或LiveApi失败回退不进入正式路径。演示/评审可以有独立明确build模式，正式build默认禁用fixture入口（显式mode=fixture也不能生成假账号/假成功），保持原4190评审不替换。应用链接按同一受控配置失败关闭。
5. 与W2核对官方登录Cookie和真实回跳方式，不自己收密码、签发假会话或在URL里放token。没有会话给清楚的官方登录入口，防止`/`与`/lab/`重定向循环；根页面/登录路径以固定官方实现为证据，不凭想象拼参数。桌面VS Code仍安全官方交接，不冒充已连通。

跑受影响的类型/构建/契约、正式/评审模式的必要边界检查与实际浏览器检查；不要为纯文案写镜像式测试，但正式禁fixture/身份入口和路由边界必须有实际证据。既有44项与17项HTTP证据不反复重跑无关部分，涉及实际客户端/配置时按共同ref复验。

交`W4-R6.md`、static包/manifest路径与hash（构建产物不入Git）、候选部署清单/回滚、中文截图/回环预览、同源路由输入表与未执行项。W1统一产物清单，W2鉴权，W3候选端点与TLS；有跨归属变更写具体建议，统筹安排。root、系统安装、集群写、发布/切流一律延后。
