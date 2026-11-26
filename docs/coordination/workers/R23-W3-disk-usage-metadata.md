# 原 W3：个人磁盘 statvfs metadata

沿原工作树/分支 `88b5dd4`，不新worker/分支。读中央 `contracts/R23-PORTAL-PERSONAL-DISK.md`，只改负责的受控模板、相应小回归/交接与自己的报告；中央操作器只读。不sudo/SSH/真实API/库/Secret/集群/用户文件，不下载/重建镜像，不修改运行中Pod。

当前active模板68050cc3…/version e4438569…，CPU环境cpu-vscode-web-v4-145-2，网关192.168.1.205。R22K Agent/SSH/网页PTY/编辑器连接已经真实通过，不返工网络/Home/NAS。a1/a2此刻用户正运行，旧版a2的紧急更新由统筹处理，不要擅自重启。

给 coder_agent 增加共享契约固定key `personal_disk_usage_v1`，Python3 statvfs固定可信Home挂载路径，输出schema/owner/workspace/volume与逻辑总/已用/可用字节，interval60s/timeout3s。身份和volume来自官方datasource及gate，不从用户参数或任意环境路径取；不du扫描、不读内容、不用root/新daemon，也不读Longhorn actualSize混作文件用量。现镜像已有Python，禁下载/重建工作区镜像。

交最小可执行模板更新包/准确命令：必须把**新增metadata的真实源码**打进新tar上传，不能复用旧529db01a源file_id宣称已有新指标；同template ID新version，保留当前实际变量/image_catalog和gateway .205，不重建模板或更换镜像。只准备、不发布，最终由统筹用正常官方API执行。与W2/W4固定JSON契约并行。

定向测真实metadata script格式/非rootstatvfs及绑定、import不调用gate/网关保留等受影响断言，不重跑旧矩阵或加SHA流程。交 `docs/reports/W3-R23.md`，不把本机脚本通过写成现网已采集，自动周期备份不是本轮任务。
