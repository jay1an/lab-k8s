# R6J统筹验收：原28项通过，剩W1保全检查与W2鉴权收尾

2026-11-14；分支`integration/review-round6-joint`，四方源码合成点`edeb77c`。
当前共同标签`coordination-round6-closeout-v1`只作收尾基线，不是发布或现场部署批准。

## 本轮已读取、合成

| Worker | 原始提交 | 集成提交 |
| --- | --- | --- |
| W1 | 498c976、d68280f | c6483bb、fd466cc |
| W2 | ded369a、b1285a4 | 25e790e、32602c0 |
| W3 | 488875d | 1665b29 |
| W4 | 83050c8、b45663e | f95f8fe、edeb77c |

读取四份W<n>-R6J与W2-AUTH5-EVALUATION；保留所有旧分支、旧产物、main和4190。
统筹只合成、验收、准备可核验输入及指导，没有代写产品修复。

## 已通过

- 用**本轮新包**`/home/jay1an/coder/target-r6j/pack`运行`r6f-candidate-probes.py`：
  原28项全部通过。W3原报告仍引用旧包/PVC的阻塞说明，在集成版本中已由W1修订关闭。
- 配置unit 20/20；Policy全量Go测试（独立PG16）及vet通过，新增角色token冲突用例通过。
- Portal45项、契约/类型、正式构建及无fixture扫描通过；17项live默认跳过后，另外在实际
  Resources→Policy→LiveApi链路跑9+8+8，25次执行通过（最上游Kube/Coder仍模拟）。
- W4真实脚本回归通过：脏产品/部署输入、source_ref override、缺kubectl、渲染失败/空输出、
  review/default等；nginx实际路径与旧六项门户检查全部通过。
- 独立Policy PG dump→restore自测通过，保留时间列后仍一致，修改Home/预留可被检测。
- 正向静态发布包生成，source_ref为`edeb77c7a7d5...`，5文件，生产模式/fixture关闭。
  文件包不等于已构建镜像，后续HEAD变化时须重建。

W3/W4本轮**本机开发验收通过，无需继续返工**；真实调度、TLS/Caddy、原生PTY/IDE/SSH仍待现场。
W1运行包/三provider以及W2多数配置/恢复修订也通过，下面只列新补测揭示的剩余问题。

## W1：恢复比较器仍有三项漏检，卷引用还有一处不一致

新增`scripts/review/r6j-database-probes.py`：使用固定官方v2.38.7真正初始化Coder schema，
API创建合成账号，实际pg_dump恢复至另一随机PG16库，再逐项改值。结束清理所有本次随机库。

| 场景 | 实测 |
| --- | --- |
| 正常官方schema dump/restore | 通过 |
| 两个空库都没有Coder表 | 错误地返回ok=true |
| 只改users.hashed_password | 漏检，ok=true |
| 保留files.hash/id，只改files.data | 漏检，ok=true |
| 修改users.status正对照 | 正确检测 |

原因：FINGERPRINT_TABLES的users字段未包含hashed_password；files配置写的是不存在的content，
实际列叫data；缺表/缺列被静默跳过。报告称“含password_hash”与实现不符。旧--execute路径仍仅
比行数，不能作为恢复成功的最终门槛。不得据此执行真实恢复或切换。

运行W3新静态组合检查发现另一处：W1的PV名已改`lab-platform-runtime`，但PVC.volumeName
仍为`lab-runtime-pack`，因此check-scheduling.sh失败。Pod.claimName与PVC名虽已相同，卷仍无法绑定。
只需W1修引用，不要再改W3默认值或节点taint。

## W2：明确环境已验证，完整候选还残留旧Secret依赖

新增`scripts/review/r6j-policy-environment.py`，将真实base与新patch用离线kustomize合成，
解析原生secretKeyRef并只填入合成凭据；实际启动最新Policy进程，公开/内部监听改为回环随机端口，
上游URL也替换为不可达回环，避免访问集群。实际desired-state已返回coder.service_port=3000。
这部分不再要求W2重复实现。

但合成Deployment仍保留base的`envFrom: secretRef: lab-policy`（optional=false），而新输入只声明
lab-policy-db/csrf/tokens/coder-read/resources-read等独立Secret。没有声明的旧聚合Secret会造成
CreateContainerConfigError，或继续注入旧combined token。新env不能消除缺失envFrom引用的启动依赖。
需W2清理/明确兼容该旧入口，并对最终清单做一次离线检查；不要伪造这个Secret让测试变绿。

## AUTH5：实际下载受阻属实，统筹已排除这一环境障碍

W2日志显示两次600秒下载仅收到Keycloak约3.3MB、JDK约1.9MB，均超时；原文件不能解压使用。
没有成熟IdP启动/OIDC/5位建号重置证据，help选项与旧哈希登录仍不足以满足需求。
尚无非空workspace/build/parameters的受限token正负用例。

统筹独立诊断发现GitHub资产流很慢，而Maven Central与Microsoft官方分发可以使用。
使用`scripts/review/fetch-auth5-inputs.py`下载到独立忽略缓存，逐段验证响应范围并核对完整SHA：

| 输入 | SHA-256 |
| --- | --- |
| Keycloak26.8.2 zip | 321ffee62ec28fab18fe885d8cd62cc814edce72a35cd062dc81b504c1a406b3 |
| Microsoft OpenJDK25.0.5.0.2 Linux x64 tar.gz | 173e8e4286289335b422b591c88a1f553fc44c701a876a7c8dd29037a598fc14 |

Keycloak从Maven Central取得，完整SHA与[上游GitHub发布API](https://api.github.com/repos/keycloak/keycloak/releases/tags/26.8.2)
提供的zip摘要一致；JDK来自[Microsoft官方分发](https://learn.microsoft.com/en-us/java/openjdk/download)，
摘要来自其[版本校验文件](https://aka.ms/download-jdk/microsoft-jdk-25.0.5.0.2-linux-x64.tar.gz.sha256sum.txt)。
未安装系统软件或修改系统Java；旧worker的partial文件未覆盖。只终止了统筹自己低速下载的进程。

缓存目录`/home/jay1an/coder/development/target/review-round6-joint/auth5-inputs/`包含zip/tar.gz、
`verified.json`、`tools-ready.json`与已解压成品：

- JDK：`unpacked/jdk-25.0.5.0.2+1`，真实`bin/java --version`退出0。
- Keycloak：`unpacked/keycloak-26.8.2`，真实`bin/kc.sh --version`退出0，输出26.8.2/JVM25.0.5.0.2。

**仅检查版本，没有启动身份服务、创建realm或做OIDC；不能把依赖就绪写成5位密码已实现。**
W2现在可直接使用这些本地工具继续原任务，不再需要root、外网许可或用户提供包。合成最小模板已在
原任务授权，可自行创建不含Kubernetes/真实计算资源的本机测试版本，不必等现有集群模板。

## 当前结论与下一步

本轮收敛为**原W1、W2继续，W3、W4本轮结束**，不新增worker。
按`docs/coordination/workers/ROUND6-CLOSEOUT.md`与两份R6C提示词补齐上述保全/依赖和AUTH5闭环。
新包中Policy等二进制仍来自7ebe39a，包含R6J最新main/token修订的最终包要在共同ref重建；旧包保留。

root、任何集群写/server dry-run、真实备份恢复、现有Keycloak、网关/DNS/TLS、镜像导入与切流
均未执行；官方Coder现网emptyDir、Home/PVC与另一套平台保持。候选尚不能进入现场部署。
