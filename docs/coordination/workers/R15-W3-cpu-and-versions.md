# 给原W3：先修真实CEL阻塞，再接CPU与环境版本

继续原工作树/分支，不新worker。先读中央AGENTS、`docs/reports/COORDINATOR-R14L.md`、`docs/coordination/IMAGE-ENVIRONMENTS-R15.md`。两用户Home真实READY、100GiB，控制服务/主机安装已完成，不重复旧Runtime/Home修复，不重做身份或整包SHA。

用户转发前又要求按3090/4090/A100具体型号申请分配，同读 `docs/coordination/GPU-TYPES-R15.md`，但**先交下面R15A小提交，不因多型号扩展拖延CPU恢复**。第二部分与W2接可信型号/显存/整卡binding和实际GPUModels约束；GPU>0而缺约束应拒绝。初期只对已核验同型节点做硬选择，普通nvidia.com/gpu加node label不足以保证同一节点混卡精确分配，不以手动VISIBLE_DEVICES绕过。GPU类型与环境镜像分离，可共用一个CUDA镜像。现有真实仅T4，多型号只能本机合成验证。

## 第一小提交R15A，最高优先，不等其他worker

统筹已在真实v1.36.6 API上复现：正常Pod省略默认hostNetwork/hostPID/hostIPC时，`deploy/lab-runtime/policies/static-rules.yaml` 中CEL直接访问不存在的字段，返回：

```text
ValidatingAdmissionPolicy 'lab-runtime-static-pod' with binding 'lab-runtime-static-pod'
denied request: expression '!object.spec.hostNetwork && !object.spec.hostPID && !object.spec.hostIPC'
resulted in error: no such key: hostNetwork
```

实际7对象apply及回退记录在中央私有 `target/prepare-cpu-r15/evidence/`，worker无需读取私有目录/Secret；这段错误与现有静态规则足够复现。统筹已仅撤回5个新准入对象，保留两个公开CA ConfigMap；旧VAP/Home/Runtime均保持，两个Namespace无Pod/未发布模板/CPU池未开。

修两条静态策略的可选字段访问，使用has/default等正确CEL语义；同时核对nodeName、volumes、ports/hostPort、replicas/securityContext等默认省略字段，别遇到一个再返工。保留所有原拒绝规则、两owner selector和Fail，不通过Ignore/清规则/默认允许来修。不要把UPDATE带scheduler的nodeName情形一律错误处理；保留原调度边界并说明。

补真正CEL求值的本机针对性测试（使用现有Go模块依赖或本机兼容CEL环境，不能只匹配表达式字符串），包含最小正常Pod/Deployment省略默认字段通过、显式true host namespace/hostPath/hostPort/privileged拒绝。测试非root只读/模板实际Pod结构。worker不接真实集群server dry-run；交清晰的统筹真实API复验manifest/命令，正例需在实际provisioner身份及可信binding下成功，不能用Quota/PodSecurity先拒绝冒充webhook通过。

只改单一静态规则和针对性检查，完成即提交 `docs/reports/W3-R15A.md` 报统筹，供先恢复CPU。不要等下面第二部分全部完成才交。

## 第二部分R15：受控模板/版本与生命周期

只负责 `deploy/coder-pilot/workspace/`、`deploy/coder-candidate/platform/` 中你的模板/发布脚本（不改统筹home_ops/rotate_coder_read）、`services/lab-runtime/` 的必要增量与 `docs/reports/W3-R15.md`，不改W1镜像/W2Policy/W4前端。

复用已接受CPU2核4Gi/0GPU、原image缓存、三provider和helper，不下载新依赖。优先给出与当前真实Home一致的CPU发布执行包，禁止使用example中错误管理员uid10002；管理员实际10000/100000，成员10001/100001。Namespace/claim从实际registration读取，不用户填。主模板仍由普通成员经官方Coder UI/API创建，必须过Policy和Runtime准入。

新镜像目录版本接线使用W2契约：image固定来自管理员已批准的environment version与具体template version；用户只选目录版本，不能任填image/tag/namespace或绕过额度。新版本可与旧版本并存，用户明确停止并等待真实release后选择更新/重建，同一Home；不因推新镜像/重启自动替换正在运行的训练，deprecated/revoked重启语义见统筹设计。CLI/浏览器入口均owner-only，dsh的Web入口需验证路径/WS代理；未支持则不伪造可用。

交付实际joint步骤：有限准入、public CA、发布→可信template/version/镜像登记→CPU开放→成员创建→Pod/Home读写→实际账本commit→stop release→同Home重建→delete仍保文件。必须说明如何取得发布管理凭据，复用统筹受控本机维护通道，不打开公共密码登录、SQL造token或给成员owner。模板import阶段与真实build gate必须区分，不能为导入成功关闭真实build校验。

无root/镜像导入/真实集群/库/账号写；所有实际操作由统筹。本轮无外网下载权限，缺依赖交W1统一限速队列。不要重构Runtime所有规则，现有home预算/观察释放等通过项保持。
