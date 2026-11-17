# 原W1：保留runner，补候选实际安装/接线

沿用原树/分支，合入 `coordination-round13-review-v1`，读中央R13验收。40项模块测试已过，runner/outbox/claim/report不重写。本轮需要的是让已存在链能安装运行，不是再新增一个“PVC已存在”的检查。

公共实际输入在 `docs/coordination/fixtures/r13-operator-public.json`：/data是ext4/prjquota、真实设备/FS UUID、已有quota-helper产物、实际Policy内部Service。候选配置/状态目录目前未安装。两用户/100GiB/既有任务见上一轮脱敏fixture，保留任务和预算。

- 提供自包含的候选安装/运行包入口、统一release/current布局、两systemd unit、实际executor/runner配置模板与所需Token/Kube引用；不要只指回泛化example或只读PVC预检。
- 旧UID/project/registry输入缺失时，交可直接在控制节点运行、默认只读的root探测：只输出卷/配额/身份注册元数据，不读取用户文件/密码/私钥。拿到该输入后能生成实际安装计划，不猜ID、不复用旧用户目录。
- 修正executor unit的AF_UNIX-only：kubectl子进程要访问TCP Kube API，实际沙箱必须能完成它的必要调用；只监听Unix socket不意味着整个进程可以禁用网络。核对helper/kubectl路径和unit中current路径一致。
- 选一种真正可达的内部传输：当前lab-policy-internal的8100是HTTP，而runner只允许真实HTTPS或回环HTTP。可交受控回环隧道及受监督依赖，或真实私有TLS配置；不填不存在的https域名，不把internal接口开放到门户，不降低TLS校验。Service token只由统筹在root私有文件注入。
- 修正preflight文档参数顺序，全局 `--config` 放在子命令前。与W3协调Home PVC配额非0/namespace owner、公共卷本轮关闭；只有实际硬配额和正确Retain卷验证后READY。

交具体待联合步骤和保数据停止/回退，可在自有临时路径/合成API验证安装布局及命令链；明确真实quota仍待root，不用FakeKube证明宿主服务已能运行。不sudo/真实队列/真实库/集群写、不读live私密、不新建真实目录或卷。只补这些接线问题，短报告 `docs/reports/W1-R13F.md`，不整包SHA/旧全套矩阵。
