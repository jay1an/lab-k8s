# R15统筹验收：尚未整体通过，已定位功能缺口

2026-11-18，新加坡时间。四份报告和实际源码已读取，新改动已合入中央用于验收，**尚未上线新镜像/后端/门户。静态CEL默认字段修正真实5项通过，但CPU完整控制链、镜像可执行性、型号授权和页面完整流程仍未通过。** 原Home两人READY/100GiB与既有服务保持；原四worker按定点修订继续，不新增。

## 已接受部分与实际结果

| worker | 已复验 | 尚未通过/未完成 |
| --- | --- | --- |
| W1 | 版本/类型metadata与准备文件存在，verify.py通过；明确CUDA/PyTorch待验证 | cpu-dev配方无法按实际底座构建/启动，未构建；Registry权限描述尚无实现 |
| W2 | 原两个R15 HTTP+随机PG用例通过，无skip | 中央两用例失败：同key重复建单、虚假模板引用可发布；类型申请/Grant/绑定/Decision未实现 |
| W3 | Runtime原Go检查通过；离线Terraform原gate 5/5；真实Kubernetes静态CEL 5/5 | 新Go Handler回归的合法UPDATE被拒；自身catalog示例被变量校验拒绝；实际目录/撤销/类型wire未接 |
| W4 | 类型检查及原两个fixture新页面测试通过 | 中央实际App流程3/3失败；交付/版本管理/型号表单等仍未完成 |

产品合流：W1 `4782b56→537e59a`；W2 `7b56d8f/8ecba48/4c9ec29→69abfdc/250fa4b/51dd80f`；W3 `0eaa084/fc63f11→1590e07/8a03c71`；W4最终R15目录中的8份前端源码和报告合入 `b7bc460/ad76fa9`。W4实现依赖的骨架提交00ca90d未列在最终报告的实现提交中，统筹已按最终R15文件差异完整合入路由/导航/文案，未夹带旧截图与其他目录差异。

## W1：实际缓存底座与配方不一致

直接读取现有 `snapshot-2026-11-13/assets/coder-web-ide/vscode-web.oci.tar` 的manifest/config和层内路径（没有重下镜像或全包SHA）：实际manifest8b4e536d…04bab，Debian13.7、USER10000:10000，entrypoint为 `/usr/bin/tini -g -- /usr/local/bin/lab-workspace`；code-server在 `/opt/code-server/bin/code-server`。系统PATH中没有npm/node/jupyter/code-server，也没有新Dockerfile假定的lab-workspace-entrypoint。

配方RUN直接npm install、未先安装npm，没有COPY离线cache或--offline，FROM也没采用已知固定底座；runtime入口不存在。metadata把底座写成Ubuntu/Python3.12，但实际CPU/Jupyter来源是Debian/Python3.13。smoke吞claude/dsh错误；verify.py仅字符串检查所以这些错误仍绿灯。源码没有实际Codex NFS状态布局/策略实现。证据 `target/review-r15/base-image-inspection.json`。

现成OCI、JupyterOCI、Node22.20 tar都已给W1准确本地路径，优先完成一次非root只读/空Home/禁网的真实cpu-dev构建与启动。Registry清单仍是草案：Namespace/Service未配，htpasswd无法单独兑现README所声称的节点只读和管理员写入隔离。Registry可留后续联合步骤，不阻塞CPU；不得把草案说成已部署或具备权限隔离。

## W2：两项真实HTTP/数据库失败

新增 `services/lab-policy/internal/httpapi/coordinator_r15_review_test.go`，使用独立新建的本机随机库，测试结束已DROP整库（包括测试schema），不接生产：

- 同一身份、相同Idempotency-Key/body，POST两次产生两个不同request_id。新写入没有使用现有幂等机制，和增量契约不一致。
- 仅填两个随机不存在的Coder UUID、任意非空证据字符串及形似digest的image_ref，publish返回200。需要核对实际template/version关联及受控构建/镜像来源，不能只检查值存在。

原 `TestR15EnvironmentAndImageRequestFlow` / `TestR15ImageRequestCancelAndReject` 两项仍通过，不能以此覆盖上述失败。日志 `target/review-r15/policy-probes.log`。

GPU完整类型链在报告中明确没做，不是已经验收的功能；params.Spec仍把所有GPU计入standard，实际Constraints.GPUModels未填，前端也没有可调用的完整型号申请/审批接口。W1/W2的T4显存metadata分别15Gi/16Gi，需明确标称SKU与实测可见显存的语义。版本撤销状态尚未进入实际启动门，deprecated后也无法通过当前published-only更新条件转revoked。

## W3：真实静态CEL通过，Go路径仍有误拒

统筹用阶段A原TLS渲染只有两owner作用域的静态规则，短暂创建4个VAP/Binding，全部工作负载请求为server dry-run：

| 实际请求 | 结果 |
| --- | --- |
| ReplicaSet控制器身份、默认字段省略的正常Pod | 通过 |
| 实际Coder provisioner身份、正常Deployment | 通过 |
| 正常Job | 通过 |
| provisioner请求replicas=2 | 对应静态VAP明确拒绝 |
| 非compute节点选择 | 对应静态VAP明确拒绝 |

5/5通过，4个临时策略按UID核对后删除，旧策略不变，没有创建Pod。这里验证静态CEL，不冒充完整Webhook/Policy/工作区链。证据 `target/review-r15/static-real-api.json`。

中央新增 `services/lab-runtime/internal/admission/coordinator_r15_update_test.go`：CREATE无节点允许、CREATE钉节点拒绝、UPDATE换节点拒绝均正确，但保持原nodeName的合法UPDATE被Go StaticViolations无条件拒绝。与CEL修正不一致，必须修实际Handler。让W3先交这个小修，之后才需要统筹重建一次Runtime；单YAML部分无需重建镜像。

离线复用provider init成功、原Terraform gate五项通过。但把worker自己的environment-catalog.example.yaml输入console，key `cpu-vscode-web-4.145.2`含点，不符合新增DNS-label验证，报Invalid value。**console exit为0但stderr有Error**，不能以exit判成功。日志 `target/review-r15/terraform/{tests,catalog-console}.log`。环境参数mutable=false也不支持文档描述的原工作区直接切换；静态map没有对接实际目录发布/撤销状态，不能称已和W2接通。

## W4：真实App提交缺口，原测试只测fixture空态

新增 `web/lab-portal/src/tests/coordinator-r15-review.test.tsx`，真实App/表单和新fetch客户端，后端响应遵循增量契约；三项全部复现失败：

- 补充说明没有进入请求，成功后被清空。
- 前端未将基础环境视为必填，按界面填完“必填”项仍发送空值，被实际后端拒绝。
- live接口200时仍无条件显示W2/R15“未接入/不能提交”文案。

此外新fetch模块绕开现有身份失效/CSRF生命周期，取消错误没有统一处理；管理员理由固定英文，testing后不能选择交付版本/available，环境版本登记/发布页面和型号资源表单缺失，成员导航没有目录入口。worker报告也明确部分未实现，不能把94个大部分历史测试当成新增完整流程通过。相关新页面尚未部署或真实网页验收。

## 收口与现场保留

修订入口 `docs/coordination/workers/ROUND15-FIXES.md`。W3先小修实际UPDATE；W2先交可执行增量契约，让W4/W3有真实接口接；W1优先可构建的cpu-dev；W4补完申请到审核交付页面。各自继续原分支，不新worker/旧矩阵/整包SHA。

本轮没有root、镜像导入、个人文件写入、生产DB/schema迁移、预算/账号/网关更改，也没有新镜像或包体下载。真实集群仅4个临时限定策略的创建/清理；最后现存准入只有旧coder-workspace-persistent-home，webhook为空，两候选Namespace无Pod；两Home仍READY/100GiB。证据 `target/review-r15/after-live-probes.json`。新模块继续只合流QA，CPU/GPU/IDE尚未实测成功，不宣称整体通过。
