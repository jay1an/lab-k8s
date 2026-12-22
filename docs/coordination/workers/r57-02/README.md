# R57 第二轮共同约定

先读中央 /home/jay1an/coder/development/AGENTS.md、CONTRIBUTING.md、docs/STATUS.md、docs/reports/COORDINATOR-R57-REVIEW-01.md、docs/coordination/workers/r57/README.md 和原本人任务。保留上轮职责和禁止生产操作等约束。原工作树继续第一轮提交，不重建、不同步整树。中央 ef83d122 已独立合入 R56，勿重复提交。先看 git status 与 git log，必要时在自有临时目录叠加测试。只修改原任务授权产品路径、本人测试与 docs/reports/W编号-R57-02.md。中央、他人目录只读。各自并行，代码与报告分别本地提交，回复提交号、复测命令和真实未测项。不 sudo、不连接真实集群或外部仓库、不执行未知镜像、不推送。

本轮接口补充优先。W3 在 registry 创建后自动异步拉取，upload 完成和静态重试也异步处理，沿用 200/201 加 checking，最终 GET verified/failed。W2 后台独立轮询对账，不依赖学生刷新。仅 W3 静态失败走 W3 retry，probe/prepare 失败由 W2 按已固定制品重新 probe 和审核，旧批准失效。W1 仅按对象 ID 与 digest 下载。W2 为作业添加一次性 lease_id UUID，传入 W1 stdin，W1 核验 /internal/r57/jobs/{id} 原查询加 lease_id，响应及作业结果带同一 lease_id。仅当前未过期租约生效。W1 prepare 保留 probe 的 Jupyter 能力，W2 以已验证 probe 结果为准。W4 从门户卡片跳转带 personal_image_id，最终 Coder 仍用 param.personal_image_id。CPU 类型固定返回 []。无真实执行结果不得 ready。
