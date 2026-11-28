# 原 W2 R28：helper 有界等待上次占用释放，避免正常快速重启直接失败

沿用原W2工作树/分支，不新worker。中央当前22a48fd（本提示词随后提交），只动
services/lab-policy/cmd/lab-policy-helper 及必要的直接测试/交接说明，不改Store准入/退账规则。

现场已确认并恢复，不需你SSH/读集群或碰用户数据：

- blush/bed3deb4…的stop job成功于2026-11-29 00:32:30 SGT；用户00:32:36启动新模板。
- 此时旧COMMITTED仍持额度，admit正确返回HTTP409、code=CONFLICT、
  **details.reason=previous_instance_still_live**，不是Jupyter/镜像/权限故障。
- 后台00:33:40自动将旧reservation RELEASED。统筹确认无旧Pod/控制器、无活跃占用后，
  按用户这次失败启动的原意只重试同规格：新build360c4bff…成功COMMITTED 2CPU/4Gi。
  Jupyter及VSCode healthy，真实Coder HTTPS /api/status、/lab均200。现在不要启停它。

现helper只发一次请求，通用4秒HTTP超时，直接把上述短暂冲突变成Terraform失败。
在helper加入最小有界等待：**仅HTTP409 + code CONFLICT + details.reason精确匹配**时，
用同一workspace/build/owner/template/transition请求等待后台正常释放再重试。
总等待默认约90秒，含请求耗时；可设置更短测试期限，有限间隔/退避，取消/信号及时结束。
保留每次HTTP请求的短超时。最终仍未释放必须非零并有清楚中文提示，不能无限等待。

禁止为了成功而清账本、抢占旧实例、直接退账、接受仍运行的旧Pod、复用别人的reservation，
或将其它拒绝当可重试：401/403、其它409/缺reason、额度不足、5xx、非JSON等保持明确失败。
不要通过message包含来匹配；当前reason在details对象，response顶层Reason并非此字段。
stdout只在成功时输出一次现有external JSON（字符串值）；等待提示仅脱敏stderr，不打印token。
同build幂等语义及GPU/SSD字符串结果保持，不新增用户可控身份、权限或资源旁路。

只补改动相关验证：409两次后200且每次身份/body相同/一次stdout JSON；其它拒绝不重试；
超时、取消及无效JSON失败闭合。使用回环假HTTP/短测试时钟，不反复等待90秒，不跑旧全矩阵。
交小提交、缓存构建的linux/amd64 helper与docs/reports/W2-R28.md，明确当前runtime-pack中
二进制替换的统筹步骤；你不做安装/镜像导入/部署、真实库/Secret/账号/集群/用户卷读写。
不改Portal/Runtime/模板，不新镜像或下载/SHA审计。其它旧workspace释放日志不在此任务。

本轮**只原W2**，独立执行，不等W1/W3/W4；其他worker暂无新任务。统筹验收后再安排helper
发布，当前已运行的blush和B ivory保持，不能把本提示词当用户允许重启。
