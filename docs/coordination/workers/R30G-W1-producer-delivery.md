# 仅原 W1 R30G：收口发送入口，不重做已过采集

沿用原树/分支，从282148c继续。读中央docs/reports/COORDINATOR-R30F-REVIEW.md。
W2/W4已验收合入中央2a79dd8，正式契约contracts/r30/HANDOFF-R30F.md可直接读中央版本；
两位不再等你修改接口/页面。你的上轮4项probe已过，不重做NFS helper/配额或Longhorn架构。

## 必修

1. producer_document 无条件放入usage，即使Longhorn measurement={}也会发送used_bytes=null，
   W2正确拒绝400。只附带有效usage；Longhorn只有位置时发location-only。NFS quota失败但
   locator有效时同样仅发位置，保留服务端旧用量/原时间。location也只发送有效观测部分；
   全部未知时跳过上报并明确记录unknown，不发空对象冒充成功、不用当前时间给旧数据续期。
   不让一个用户的缺样本/绑定异常阻断其它用户或把周期服务整体退出。
2. lookup可以用PV.spec.csi.volumeHandle，但POST volume_name必须保留Policy/registry登记的
   Home卷名（当前binding.volume），不能把Longhorn内部handle覆盖它。中央不同PV/handle场景
   已实际返回409。内部可另存handle，不能修改登记或接受错卷来绕过409。
3. send当前urllib默认跟随302，中央两回环origin证明测试Authorization被带给另一个地址。
   发送仅到配置的确定目标，拒绝所有重定向即可，不靠Origin请求头校验目标；校验URL的scheme/
   host/port及禁止userinfo，内部采样不继承系统HTTP代理，不打印token。允许受控内部HTTP/
   回环合成测试，HTTPS校验保持，不增加外网测试或放宽目的地。
4. KubectlClient实际命令应将Longhorn Node/Volume/Replica映射为nodes.longhorn.io/
   volumes.longhorn.io/replicas.longhorn.io；PVC/PV仍用正确core资源。当前Node回退会查core Node。
   保留你已通过的绑定/UID/diskUUID/真实副本解析，不改变业务/挂载/调度。

只补上述入口接线与必要目标测试。保留--once/默认不发送，参数超时/重试必须有限合法；收到
SIGTERM后不再发后续用户/新重试，停止采样而不操作用户工作区或磁盘。交明确一次采样与
周期入口示例、受控私有配置、合成W2合法请求；不要求安装/运行root服务或读取真实凭据。

## 验收

先运行中央scripts/review/r30f-producer-probes.py --source <W1> --out <你自己的target路径>。
它调用你的真实build入口，生成5份producer-cases.json，并检测回环302不泄漏凭据、CLI Longhorn
资源正确。入口若合理改名，提供如何适配测试，不改安全/数据判据。

再用中央scripts/review/r30-run-policy.py --source <中央或W2当前源码> --producer-fixtures <生成文件>
做5场景真实HTTP+随机PG联调；不需改W2代码。NFS真0、Longhorn位置、NFS失败时有效位置、
location-only正例、不同PV/handle都应通过；旧missing/null拒绝和原子写入目标仍应通过。
只有fixture时钟可对齐，不得在测试里手动删掉你实际请求的usage或替换卷名后称producer通过。
回环token全为合成，不访问真实集群/Secret/账号/用户文件，不sudo、不部署/扩容/迁移/启停。

小提交及docs/reports/W1-R30G.md。只原W1工作，无新worker/自动消息，不旧矩阵/SHA审计或下载。
最终由统筹合流验证，W2/W4不用重做各自已过项目。
