# R6E-B验收：基本过滤与登录通过，三个实际入口问题待修

2026-11-15 UTC。原W2提交`d6588d2`，继续`worker/w2-round6-auth-evidence`。
本批只涉及独立实验客户端与报告；A批E1/E6结论保留，未重复清理/workspace/Go/Portal套件。

## 已复现通过的部分

- 原`auth5_origin_test.py`11/11、exit0：默认checked opener能阻止外部/未登记端口跳转，
  HTTP多跳A→B→外部在第二站被阻止，正常相对redirect可用。
- 真实Keycloak/Coder鉴权实验49/49、统筹独立9/9、exit0。四凭据矩阵语义保留，绑定账号
  UUID不变、正常Lab回跳、signup=false未知身份不建号均保持。
- 独立CookieJar测试验证已登记HTTP上的restart适配可用，其他domain/path与普通Secure
  cookie仍遵守Jar约束。IPv6与默认端口归一、默认/显式checked opener过滤均通过。
- 手拼整个Cookie Header已经删除，HTTPError采用实际错误URL，A批私有配置和清理源码未改。

## 独立测试发现三个缺口（四个失败用例）

```sh
python3 scripts/review/r6eb-origin-review.py
```

该QA只启动两台自己的loopback HTTP测试服务，不连接外部站点、真实数据库或Keycloak。
调用实际`http`/`browser_login`，不替换worker协议响应：共9项，**5过4失败、exit1**。

| 缺口 | 实际观察 |
| --- | --- |
| 传入普通opener绕过逐跳过滤 | A被登记，B端口未登记；`http(..., opener=普通CookieJar opener)`跟随A的302，B实际收到1次请求；默认/checked opener对照均阻止B |
| 实际form action没有urljoin | `browser_login`收到同来源`action=/submit`，抛DisallowedDestination，注册服务未收到POST；源码只html.unescape，原测试却对自行urljoin的值直接调Origins.check，没覆盖实际函数 |
| 空userinfo未拒绝 | `http://@127.0.0.1:<已登记端口>/`和`http://:@127.0.0.1:<端口>/`均被允许；`if u.username or u.password`漏掉空字符串 |

第一项不是仅仅允许任意外部调用者自带不安全工具：run_session中初始OIDC、admin、Bob、Erin、
legacy等路径仍自行build普通opener并传给Client.request，因此源码实际入口就存在该绕行方式。
测试采用的是自有未登记loopback服务和合成表单，不发送真实凭据，也未访问evil.example。
恶意绝对form action的实际入口反例被阻止，说明默认检查有实效，但不能代替缺失路径。

证据`target/review-round6-auth-finish/b-origins-c4f87015/review.json`，源码SHA
`30c785745627fd7b94b2f411eb04631caad66b39d7107e73bc5abdb0e00fcd88`。
真实登录证据`target/review-round6-auth-finish/auth5-3707ed22/review.json`：49+9全过，
四个自有随机库收净。11个worker测试与上述额外测试范围不同，不能合并成“全部边界通过”。

## 下一步

原W2按`docs/coordination/workers/R6E-W2-B-FIXES.md`只修这三个B批问题，并用实际入口补回归。
A不返工，C有数据迁移/E4余项仍待B关闭后进行；不新增worker或分支。
HTTP实验仍不代表真实浏览器/TLS/生产接线；root、集群写、真实库/账号/已有Keycloak、
网关/DNS/TLS、NFS/配额和部署切流未执行，4190与旧平台保留。
