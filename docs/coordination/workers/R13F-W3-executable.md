# 原W3：把CPU接线从说明变成可执行入口

沿用原树/分支，合入 `coordination-round13-review-v1`。只补 `COORDINATOR-R13.md` 中实际阻塞，不重新盘点旧归档/整包SHA、不联网重新下载。真实缓存引用/CA/当前候选域名已有，不重复把镜像“待导入”和所有DNS/TLS当作已确认阻塞。

1. **CPU确实0GPU**：两份var-file的gpu_model=Tesla-T4使真实gpu_count默认1，统筹已用console复现。CPU-only profile必须默认0且不提供GPU选择，CPU2/内存4在创建参数或模板默认中实际落实。保留其它模板可按授权用GPU，不全局删掉能力。
2. **Home先能创建**：初始namespace零CPU/GPU可以保留，但persistentvolumeclaims=0阻止Home。按最小Home方案配置PVC数量/存储额度，和W1约定公共卷暂不开；不更改用户DB预算。
3. **确实不挂公共卷**：当前main.tf里datasets/models卷与mount无条件生成。增加与profile匹配的明确选择，使最小CPU仅依赖Home，不假设旧namespace PVC可用；保留将来只读公共卷能力。补齐模板必需的 `coder-ca` ConfigMap（公开候选CA，不是私钥）及必要连接前置。
4. **真正可执行的导入/发布**：当前脚本完整输入也只echo，--apply永远拒绝。提供默认只计划、显式执行真的走官方v2.38.7 API/CLI的入口；复用 `deploy/candidate-config/identity/publish_template.py` 的已有上传/版本轮询/读回逻辑或补成可用工具，包含实际profile变量、受控版本登记输出和成员权限校验。Token从私有文件/env读取不打印，支持显式候选CA并校验TLS；验证真实CLI参数，不再打印login --url这种不存在的用法。
5. 使用真实API支持的模板权限；不要写“给版本设ACL”而不验证。若许可/版本限制，明确失败并提供受Policy owner/template/version白名单和Kube RBAC约束的可审查方案，不绕许可、不默认everyone可用。用本机隔离官方Coder/自有随机库或受控协议fixture证明实际执行路径，不只测缺参拒绝。
6. 顺序按Namespace/准入基础→Home→Runtime依据Policy投影且确认计算quota允许目标→模板向两成员发布→CPU创建/停止/同Home重建。不能等建Pod后才从零额度激活；保留用户24CPU/64GiB/100GiB预算与有效Grant语义。区分候选主域名已可用和IDE通配DNS仍待现场验证。

给出可运行的导入/执行计划与成功证据，root/真实API/集群写仍由联合窗口完成。原W1补安装接线、W4补后台刷新；缺实际Secret只留引用，不以此为由省略可执行代码。交 `docs/reports/W3-R13F.md`；不改W1/W4范围，不新worker。
