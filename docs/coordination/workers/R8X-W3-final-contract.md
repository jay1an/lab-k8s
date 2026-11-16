# 原 W3：核验官方配置、证书与最终实际对象

沿用 `/home/jay1an/coder/worktrees/w3-round6-joint` 和现有分支，不新建。先读中央
`/home/jay1an/coder/development/docs/reports/COORDINATOR-R8P.md` 及
`/home/jay1an/coder/development/docs/coordination/workers/ROUND8-EXECUTION-FIXES.md`。
共同定位 coordination-round8-execution-review-v1，产品4364af1已含本轮W1/W2/W3实物。
安全合入共同版本并保留自己的工作；不要继续等旧W1。修改仍限自己部署/模板目录与报告。

已过：逐组件kind、镜像占位阻断、W1路径/PG地址、三UUID范围反例、CA非空、同源三分流/
候选discovery/其它realm拒绝、回滚顺序。不要重写 Go 或重做旧网页与身份矩阵。

只修以下未通过项并完成实际合流：

1. 真正消费 W2 同一份 OIDC-only patch/config/Secret映射，不能另写“等价配置”。现用
   CODER_DISABLE_SIGNUP 不生效；官方 v2.38.7 --write-config 实测 allowSignups=true、
   scopes=["openid profile email"]。最终必须用正确官方开关，解析得到false和三个独立scope，
   单一issuer、email限制、signup/GitHub/password禁用、回调/退出/Secret两端一致。用官方
   binary --write-config检查最终env+args；不要启动或读取现有Coder。保留生产HTTPS。
2. 同一TLS输入验证 CA→serving证书链、私钥pubkey匹配、精确SAN、有效期；当前A证书配
   B CA或B key都exit0且输出apply文件。缺文件/错配/失败重渲染都不得留下旧可执行目标。
   不强行关闭证书验证；三个caBundle与实际Runtime Secret来自同次通过的输入。
3. 完成全平台引用与顺序检查：Namespace先存在，ServiceAccount/PVC/Secret精确同NS且
   所需key存在或有明确可信的已有对象输入证据；缺项写blocked，不写stage-A.yaml。
   当前只补合成image字段和一个SA隔离kind缺口后，42对象exit0但缺lab-candidate-r8与
   10个凭据Secret。不能把64位字符串当真实image provenance。缺镜像/私有输入可明确
   blocked，这不影响本机验证完整正负对照。所有phase失败（包括早期解析/参数）都处理旧包。
4. W1/W2实际输出需由明确路径/manifest输入并核对当前共同ref/hash，不能只消费源码静态
   示例或报告。Policy源码当前没有ServiceAccount而sources要求它，需要按真正SA用途对齐。
   生成PG的Secret名与静态PG样例不同，不混用；required-input清单从最终消费物导出。
   明确身份bootstrap/RO token的阶段依赖，不能把这些尚无的Secret当成A阶段既有。
5. Service NodePort30080/30081/30082/30083、实际host Caddy来源NetworkPolicy覆盖、IdP
   HTTP后端与公开HTTPS issuer路径、正式CA信任和必要出站通信真正合进最终计划。不能
   只把patch放在旁边。现有Caddy路由正反例已过，不重写它；联合防火墙验证要测HTTP
   NodePort真实服务，不能对HTTP端口用curl -k https然后把协议错误当“管理路径已封禁”。
6. 最后合流基于本次共同版本及W2这次修订，记录具体commit/各输出文件hash、阶段操作
   命令和Ready门槛。修JOINT-OPS开头在namespace创建前apply TLS Secret的顺序；缺真实
   输入列准确最后操作，不再让操作员临时补实现。原正确回滚顺序保持。

只跑受影响项：中央 r8p-execution-probes.py 的W3项、r8j-platform-probes.py 和官方配置
解析；TLS正常/错CA/错key/失败旧文件、missing-private-inputs都要行为证据，不能只检查
字符串非空。三方真producer+合成外部输入的正例要明确标记合成，不宣称现场已部署。
交 W3-R8X.md、提交及实际文件映射/阻塞清单；明确哪些输入来自W1/W2本次commit。
无root/sudo、任何集群写/server dry-run、真实库/账号、NFS/配额、镜像导入、DNS/正式
证书/网关变更。W1/W4暂不派工，旧数据保留，4320/原TTL不动；不自动发其他会话消息。
