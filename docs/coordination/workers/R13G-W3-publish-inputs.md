# 原 W3：只补真实发布请求与可运行 CPU/CA

沿用原分支/树，合入 `coordination-round13f-review-v1`，读 `docs/reports/COORDINATOR-R13F.md`。CPU 默认/1PVC/公共卷开关方向已过，不重新盘点镜像。W4 已上线，不改其范围，不新 worker。

中央实际运行完整成功回环协议：`scripts/review/r13f-entry-probes.py`；可复现 publisher exit 0，但抓到真实 version 请求仅 `lab_policy_helper`，create template 仅 name/version。关闭端口的 Connection refused 不是发布正例，不能证明参数/权限生效。

1. `--var-file` 必须传到真实官方 templateversions 的 user_variable_values（按 API 所需字符串编码处理 string/bool/list/map）。不是打印变量名。实际 CPU profile 的 compute_node、备用节点、固定缓存镜像、2CPU/4GiB/0GPU/禁公共卷必须到位；可信 personal_homes 与公开 CA 由联合输入文件提供，不能默默丢弃或接受用户自报 Home。输出只读回官方 IDs，不泄露 token。
2. 修正 cpu profile 的 `gpu_pool=cpu` 与现有变量 validation 冲突。console exit 0 仍会在 stderr 报 Invalid value，测试必须读诊断并证明真实 profile 无错误，不能只截默认值。保留真正授权 GPU 模板能力。
3. `allowed_member_roles` 是配置契约，不是官方自动执行的 ACL。目前 publisher 忽略它和 --members，且默认创建会给 everyone 使用权。用官方支持的私有创建/ACL，检查两个 UUID 的真实权限读回与第三身份负例；若许可限制就明确失败，不假报成员受限、不绕许可。Policy owner/template/version 白名单也必须有可执行登记输出。可复用已有独立官方 Coder/随机库实验或完整协议正例；协议只能证明请求/处理路径，权限语义不能当真实服务器已验证。
4. 支持显式 CA 文件并真正送给 HTTP 客户端 TLS context，信任候选公开 CA、不关闭 TLS 验证；只把变量写进打印计划没有用。CA 进入工作区后须实际用于 Agent/IDE；无 CA 时脚本不能无条件 cat 不存在文件。候选私有 CA 缺失时可以明确拒绝发布，不能宣称系统 CA 可以连该私有站点。
5. 当前固定 `coder-ca` ConfigMap 每工作区都创建，不符合 provisioner RBAC（没有 configmaps）且同 owner 多工作区争用。优先联合 namespace/bootstrap 管公开 CA 或独立工作区方案，不为此扩大 provisioner 权限；检查同 Home 两工作区/删除一个不会破坏另一个。
6. 联合顺序把 Runtime 按有效 Policy 授权投影并核对额度，明确放在发布/创建之前，不在第7条才补“应先执行”；实际缓存镜像无需重导入，候选主域名已可用，仅 IDE wildcard 待现场。保留 24CPU/64GiB/100GiB 预算，不 seed、不发布 live。

只跑这些目标流程，检查成功请求体、参数与权限读回、私有 CA/缺 CA、实际 profile 诊断。主干 publisher 是共享入口，允许本任务定点修改它并保留旧调用兼容，别再只写 wrapper 的 echo。交 `docs/reports/W3-R13G.md`；不 root/真实集群写/读 live 私密，不整包 SHA。
