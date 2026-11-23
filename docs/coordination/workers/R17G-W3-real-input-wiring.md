# 原 W3：修实际输入接线和校验

沿用原分支，检查包 `target/ssd-pilot-r17/platform-d76dd806`，W1固定 `f6f9e90`。本次只修两项，不重做产品/镜像/全树SHA。

1. `stage/preflight.py`目前仅检查None。统筹实跑admin/member/backend/space全为bad、UID/GID/project为0、预算/额度为-1，仍exit0/ok=true。按真实协议校验类型、身份、正额度/预算、占位值和关联；非法输入必须非零。backend_id按实际Policy字段处理，不能乱要求UUID。
2. 完整输入目前只用于缺失检查，随后 `render.main()`不接这些值；映射表不能代替接线。让实际阶段产物消费输入，生成一致的主机配置/受保护注册payload/两owner作用域/执行计划，Secret只引用不输出。space_id由正常API创建后取得，不在创建前要求操作者凭空填一个；按阶段拆前置条件，未满足不能宣告可执行。

现场token/CA/挂载/quota/CSI缺失可以正常阻断，保留，不填假值或假Ready。`--w1-only`只能表示结构检查通过，输出明确不等于部署就绪。

给W5一个确定性合成正例，断言更换两owner/节点/预算会改变对应最终产物；加上述非法负例。只在新包目录运行渲染，拒绝时不留旧绿色执行产物。交 `docs/reports/W3-R17G.md` 与新包路径，写准确执行命令。修好后原W5按R17任务复验，不新worker。

不root/SSH/kubectl/真实库/Secret/实际data/部署/下载。另请W5将具体验包问题保存中央 `docs/reports/W5-R17.md`，目前该报告尚未找到。
