# R7修订：原W2/W4，先补真实身份与代理边界

本批真实OIDC/回收及代理/退役已通过，当前仅按[R7H-W2](R7H-W2-handoff-locale.md)与[R7H-W4](R7H-W4-browser-finish.md)收尾网页交接和浏览器；下文已过部分不重发。

先读`/home/jay1an/coder/development/docs/reports/COORDINATOR-R7.md`。
两方已导入`integration/review-round6-closeout`，R7首次未通过，不能开始现场部署。
继续原W2/W4、原分支，不新增worker/代理；W1/W3、C2/A/B/C1不返工。
C2最后格式小项已通过，两份fmt=0；不用再次跑原32项。

| worker | 当前唯一修订提示词 |
| --- | --- |
| 原W2 | R7F-W2-oidc-lifecycle.md |
| 原W4 | R7F-W4-proxy-browser.md |

W2补OIDC身份与真实自检、正确身份阶段配置、候选运行/回收和交接来源。
W4补固定代理目标、运行期退役与浏览器验证。可并行做自己的部分；浏览器完整联调必须
使用修订后的W2实际后端，不以fake-cookie/原生密码会话或模拟后端替代。
共同handoff字段、路由、scope和v1.1/v1.2按ROUND7-IDENTITY-CANDIDATE.md保持，
修订不是重新设计协议。需要共同字段变化先提出具体依据，由统筹统一更新。

先提交实际源码再启动，handoff source_ref应包含运行实现；handoff指向活的当前run。
临时路由/入口fixture用随机端口，结束清理，不长期占用默认4290去阻塞真候选。
报告给出准确commit、实际命令/通过与失败/未执行和本次交接绝对路径，不贴密码token。

只跑受影响的新候选/代理/浏览器及必要回归；不重跑C2/A/B/C1、Go/Portal历史全套。
源码/报告入Git，生成dist、截图、日志、身份数据进忽略target。worker不自动消息其他任务。
root、集群写/server dry-run、真实库/账号、已有Keycloak、系统证书/安装、网关/DNS/TLS、
NAS/配额、镜像导入和切流仍不做；4190与全部既有服务保留。
