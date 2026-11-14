# R6F：关闭候选材料缺陷，继续原四位worker

基线 **`coordination-round6-review-v1`**，只代表已合成待修订，不代表部署通过。
先读 `docs/reports/COORDINATOR-R6.md`、本文件、自己的提示词、AGENTS与root边界。
在自己干净的原工作树从此标签新建 `worker/w<n>-round6-fixes`，保留旧分支和产物；
有未提交改动则先保全，不强制切换/重置。不要在统筹目录开发，不新开worker/子代理。

## 统一输入

以下是候选提议/开发接缝，尚未创建DNS、证书或网关路由。

| 项 | 共同值 |
| --- | --- |
| 官方Coder | 固定v2.38.7原始成品，不编译fork |
| 原始二进制SHA | `5f21f1f135757dc2e9fce89cc210819fe04db395ad00dcbd60b7fcaf05891859` |
| 官方amd64镜像digest | `sha256:16d20b8bdda73cda5eb5f00d3992dc1a18f797f41422099761a798756dfdcc74`；沿用已有核验记录，实际镜像未导入 |
| 主站origin | `https://coder-candidate.lab.internal`；默认443按浏览器规范省略 |
| 应用hostname | `*.apps.coder-candidate.lab.internal`；不带scheme/路径 |
| Coder内部 | `http://coder.lab-coder-official.svc.cluster.local:3000` |
| Coder namespace/Service/Pod兼容标签 | `lab-coder-official` / `coder` / `app=coder`，兼容现有Runtime投影 |
| Policy公开 | `lab-policy-public.lab-policy.svc.cluster.local:8099` |
| Policy内部 | `http://lab-policy-internal.lab-policy.svc.cluster.local:8100`；不进外部路由 |
| Resources | `http://lab-resources.lab-resources.svc.cluster.local:18710` |
| 门户 | namespace/Service `lab-portal-candidate`，8080，路径`/lab/` |
| 运行包 | 只读挂载`/opt/lab/runtime`；bin/terraform、bin/lab-policy-helper、providers/、terraformrc、完整哈希/版本/执行位 |
| helper环境 | `LAB_POLICY_INTERNAL_URL`上面的内部地址；`LAB_POLICY_PROVISIONER_TOKEN`仅Secret引用 |
| 数据库 | `lab-platform`独立持久PG18.6；Coder/Policy独立库/角色；PG16仅回环合成测试 |
| disabled | Premium、Scratch继续关闭 |

采用 **官方Coder镜像+只读运行包PVC** 的共同形态；W1不再把另一个定制Coder运行镜像
作为W3的隐含依赖。若保留旧runtime Dockerfile，明确恢复用途并修正校验路径。
PVC必须在Coder所在namespace绑定，不能跨namespace挂载；卷内provider、helper可执行且镜像目录一致。

入口线索：已只读识别host服务 `lab-portal-gateway.service` 执行Caddy，但其配置目录普通用户不可读，
尚未证实具体443路由。不要再假设存在ingress-nginx，也不要提权读取；W3交准确待核对项，
W4以显式网关输入/阻塞状态代替写死不存在的namespace。没有现场路由证据就保持待联合验收。

## 统一边界与完成标准

- 继续统筹指导/验收、worker实现。所有产品、打包器和操作包修复由对应owner完成。
- 普通用户构建、隔离随机PG、回环官方Coder、离线渲染可做；root、集群写含server dry-run、
  真实DB备份恢复、宿主挂载/NFS/配额、系统包安装、镜像导入/推送、网关DNS/TLS写留联合验收。
- `secret://...`只能是评审描述，不能直接注入不支持解析它的二进制。交原生secretKeyRef或明确
  离线输入/渲染契约，拒绝未解决字段。跨namespace Secret不能直接引用。
- 不修改冻结v1.1/v1.2契约、不关闭gate、不自动接管旧账号/模板/工作区/另一套平台。
- 用户已明确新设/重置必须支持5位；优先评估独立IdP+官方OIDC，见 `../AUTH-FIVE-CHAR-OPTIONS.md`。
  W2追加 `R6F-W2-five-character-auth-evaluation.md`；其他修订继续，不改上游、不接现有Keycloak。
- 专用普通账号+受限read scopes已初步可用；W2补有数据的正负验证，不能再写成只能Premium/全权限。
  用户名/免真实邮箱适配和真实迁移仍是下一道明确验收门，不声称仅跳转官方login即满足。
- 合成测试必须随机新建、异常也清理，只清理自己创建的对象；不得先DROP固定名字数据库。
- `scripts/review/r6-candidate-probes.py`记录首轮复现。可以用`--repo 自己工作树 --section ...`参考运行；
  不修改/屏蔽统筹用例来凑通过。它有些布局检查针对首轮故障路径，新实现采用等价有效布局时
  在报告解释，由统筹调整验收方式。新测试需验证最终行为，不能只断言文件名或自家样例。
- 每位只改自己的范围，最终报告 `docs/reports/W<n>-R6F.md`，说明commit、实际执行及退出码、
  测试/模拟/现场边界、输入输出、产物source_ref/hash及未完成项。共享STATUS由统筹更新。
- 提交完整代码后再生成标明精确ref的包；禁止把旧dist贴上新ref/新公开配置。镜像未构建即未构建，
  不冒充OCI digest。不要将不依赖提权的Go构建/helper打包继续留给统筹实现。
