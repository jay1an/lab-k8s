# R23 验收：W3接收，W2/W4定向返修

2026-11-26。读取 W2 `1870db2`（产品9a8354c）、W3 `a3eb8a4`（产品fa8dce7）、
W4 `46bbc2f`（产品a0debc2）三份报告并实查，**本轮尚不能发布**。

## 已接收

W3采集脚本与模板合入 `0755f1f`，报告 `ed264de`。中央普通用户 statvfs 脚本测试通过；
Terraform fmt通过，validate复用W3已有本机provider缓存通过（中央自身未init的目录缺缓存，
未为此下载）。实际新tar包含新脚本。没有上传/切模板/重启a1或a2，现网尚无新指标。
交接中“添加静态version白名单”与实际Policy不符，统筹已在操作说明修正：保留原批准
template→CPU映射与官方build/version校验，不伪造配置表或改DB。

## 未通过及依据

- W2实际metadata路由404；官方三read scopes能读200的 `/workspaceagents/{id}/watch-metadata`
  是SSE，项为description.key与同级result，现parser也不识别。现代码还接受error结果，
  缺数值可默认0；对100候选串行读长连接会拖慢Home。
- W2 spec/version仅取最新binding，不比较当前官方build；outdated未从真实producer生产，
  旧binding可被套用到新/失败build。该项为代码审查，须补定向动态回归。
- W4实际HomeCard仍标题“个人存储 Home”；完成备份时间仍只取active；manual仍保存自动开；
  CPU免审批仍先填用途/时长再提交才显示提示。这些与其报告的完成描述不一致。

新增定向测试：**Go 3项失败、页面4项失败**，均可独立复现；无真实库/集群写。
入口 `scripts/review/r23-regressions/run.py`；日志在 `target/review-r23/`。
metadata只读现场证据在 `target/prepare-home-r22f/evidence/r23-metadata-{route,watch}-probe.json`，
本机测试使用相同wire结构的合成磁盘值，不冒充现网已采集。

## 下一步

原W2/W4可同时发 `R23F-W2-real-metadata-build.md` / `R23F-W4-visible-flow.md`。
W2先交生产DTO小ref，W4最后接线；原W3暂时无新活，W1/W5也无需新轮。
统筹之后直接复测、合入并准备Policy+Portal发布及新模板源码版本，不重做已过NAS/存储试验。
当前两workspace保持运行，不执行旧trial全stop/cleanup；不自动加额度、不动.kube及W5文件。
