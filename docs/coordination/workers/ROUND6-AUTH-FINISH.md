# R6D：仅原W2完成鉴权证明

共同基线`coordination-round6-auth-review-v1`，来自`integration/review-round6-closeout`。
先读`docs/reports/COORDINATOR-R6C.md`和`R6D-W2-auth-completion.md`。
W1/W3/W4本轮本机验收通过，无需继续返工；不新增worker/代理。所有真实现场验收仍未完成。

W2从此干净标签创建`worker/w2-round6-auth-finish`，使用自己干净工作树或先保全未提交内容。
**不要把109c866整体合入新分支**：它误包含507个Keycloak/数据库/日志生成文件。集成基线已只
保留必要源码/报告，并增加ignore。保留原分支本地取证，不发布它、不清理未知数据或改写别人历史。

原R6F AUTH5完整要求继续生效；当前不再是“没有Java/IdP成品”，也不是官方不支持账号转换：
工具已就绪；统筹通过标准参数、真实数据库及全新登录验证了同一个账号可转成OIDC。
剩余是修复提交的实验流程，补齐有数据的权限/迁移/撤销证明，再评审正式接线。

继续官方Coder原始成品、独立Keycloak测试、无真实邮箱、5位新设/重置、UUID/Home不变；
不采用直接写密码表的运营路径，不把IdP角色自动当Lab管理员，不修改冻结v1.1/v1.2接口。
不将实验配置直接复制成生产默认，不把HTTP客户端协议模拟当真实浏览器/TLS验收。

允许仅localhost的新Coder/IdP、自己的随机PG库与合成无Kubernetes资源模板；不要再等现有模板。
root、集群写含server dry-run、真实Secret/hash/备份、现有Keycloak、宿主socket/NFS/配额、
网关/DNS/TLS和镜像导入/切流都留联合验收；4190及旧平台保留。
统筹继续只指导/合成/验收，产品与实验修复由W2完成。
