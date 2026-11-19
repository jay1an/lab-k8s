# R15P：五方报告复核与未完成项

2026-11-19（新加坡时间）。用户要求查看各worker报告。W1/W2/W3/W5 R15P均找到；W4本轮未派任务，最新仍为R15G，不需要补一份空报告。本轮没有部署、节点导入、镜像层下载或真实库写。

## 分项结论

| worker | 已交付/已验证 | 尚未完成或新问题 | 判断 |
| --- | --- | --- | --- |
| W1 76c25d2 | CPU OCI导入脚本/handoff；580驱动后的CUDA候选方案 | CUDA没有下载/构建；成对改ARCHIVE+REF可通过旧r15j；handoff禁止覆盖entrypoint与已验证Coder模板矛盾 | 部分交付，暂不发节点导入命令 |
| W2 f27b74f | 多卡计数、容量缩减释放修复；W5目标10项绿 | HTTP丢失body.observed_at；Resources循环、时效失效、外部占用来源/去重、绑定硬件不可变仍未完成 | 两旧bug关闭，GPU整体不批准 |
| W3 a424e14 | CPU-only Jupyter profile、14项Terraform；同源前缀方案 | healthcheck仍根/api/status必404；官方Coder代理前缀、owner保护未做真实链验证；新工具profile与GPU消费者仍是准备 | Jupyter候选未过上线门槛 |
| W4 b22deab / 4b2f595 | 旧统一客户端/版本管理交付 | 本轮没有新任务/报告；GPU型号表单尚未接 | 无新报告属正常，可恢复明确的型号表单任务 |
| W5 R15P两批 | W1默认/拒绝路径、W2两个旧失败和新增边界、Jupyter前缀HTTP与kernel WS；发现healthcheck缺陷 | 未覆盖成对旧镜像替换、真实HTTP观测时间、官方Coder代理认证链 | 已有结果接受其实际范围，补漏检即可 |

## 统筹新增最小复现

### W1旧镜像错误通过

在原W1工作树仅预检，未执行ctr：同时设ARCHIVE为旧 `target-r15j/cpu-dev.oci.tar`，REF为旧993d1311…，脚本exit0并打印preflight ok。已知本批应只有新2bfaec20…/configa72…。脚本从可覆盖REF反向取“期望摘要”，所以两项单独负例通过不证明整份交接冻结。

另有 `HANDOFF.json` startup写“keep it; do not override”，而现已跑通的模板明确是tini→CA/NSS准备→官方coder_agent.init_script；基础lab-workspace不是通用Coder Agent入口。不能根据这份文档删掉已验证启动链。导入回读也应核对精确ref+manifest，不能只grep到同族旧镜像就算完成。

证据：`target/review-r15p/w1-paired-old-image.log`。不要求重算1.7GB归档全SHA，只固定并检查小manifest/config身份。

### W2 HTTP观测时间丢失

新增真实HTTP handler→合成PG回归 `TestCoordinatorR15PRefreshHTTPUsesObservedTime`，独立server的注入时钟与墙钟一致。第一次提交观测05:12:03Z返回200，数据库却存server时钟05:12:05Z；再次提交更旧一分钟的观测仍200，预期409。`gpu_refresh.go`读取了body.ObservedAt用于年龄检查，却把s.now()传给Store作为observed_at。

这不是Store层“倒退拒绝”用例已经通过就能覆盖的情况。保留原两个刷新bug已修结论，新增HTTP缺口必须修；还需区分观测时间/接收时间并在来源失效后停止新占卡。

fixture：`scripts/review/fixtures/r15p-observed-http_test.go.txt`；日志 `target/review-r15p/observed-http.log`，exit1。仅自建随机回环库，finally DROP，无真实账号/Secret。

## Jupyter验证层次与官方源码核对

W5的9项是实际Jupyter进程在指定base_url下的直连测试，含静态资源/kernel WebSocket，具有价值；它没有经过实际官方Coder路径代理或验证Coder owner-only授权，因此不等于完整链路通过。模板真实token为空，补测也应与部署模式一致。

健康检查root404/base200已由W5实际复现。除此之外，官方v2.38.7路径代理会取应用相对路径并在转发前替换请求路径；目前应用URL仍是端口根路径，而Jupyter只在完整base_url下服务。**据此推断**仅改healthcheck可能仍有代理路径问题，需W3/W5核对app上游base路径并给请求证据，不在此将推断写成现场失败。参考 [官方固定版本代理源码](https://github.com/coder/coder/blob/v2.38.7/coderd/workspaceapps/proxy.go)。

本轮不合带已知缺陷的Jupyter代码，不碰保留给用户的cpu-agent-r15n。既有CPU SSH/终端/VSCode/Home此前真实通过，不需要重跑。

## CUDA已核对的事实

用户580.178.04驱动证据已经具备。NVIDIA的CUDA12.8 Update1对应Linux驱动版本表列570.124.06；580.178.04满足该版本下限。[官方发行说明](https://docs.nvidia.com/cuda/archive/12.8.1/cuda-toolkit-release-notes/index.html)

PyTorch官方提供2.7.1的CUDA12.8安装组合，T4在NVIDIA能力表中为7.5。可继续验证W1已提出的12.8.1 devel + 2.7.1 cu128候选，不能再把“等待驱动/仅待核对资料”当全部交付；仍要固定具体amd64镜像/wheel并真实构建，sm_75二进制覆盖与T4运行未证明。[PyTorch官方历史版本](https://pytorch.org/get-started/previous-versions/)，[NVIDIA计算能力表](https://developer.nvidia.com/cuda/gpus)

无GPU时，PyTorch2.7.1的get_arch_list可能因is_available=false返回空，不能单凭空列表判定wheel无T4支持。本机可检查fatbin/编译目标，真实T4验证留统筹；参见 [固定版本实现](https://github.com/pytorch/pytorch/blob/v2.7.1/torch/cuda/__init__.py)。不要为候选构建升级宿主驱动；下载仍总5MB/s且先缓存。

## 下一步

[R15Q发送顺序与提示词](../coordination/workers/ROUND15Q.md)：原W1/W2/W3/W4/W5可同时开始。W3优先Jupyter小修，不等GPU或新镜像；W1先修导入交接再实际CUDA构建；W2优先HTTP时间小修并完成实源/冻结约束；W4基于已交公共型号字段接表单，不等GPU现场；W5按小提交分别复测，不等所有任务齐交。无需新worker，本轮不请求用户再做sudo。
