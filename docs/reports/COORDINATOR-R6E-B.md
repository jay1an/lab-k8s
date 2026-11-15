# R6E-B验收（持续更新）

## 最新：B批通过，进入C1有数据迁移

2026-11-15 UTC。原W2提交`78433ea`已导入`90fd823`，三个入口问题已修回源码。
B批本机验收通过；A结论保持，整体尚未完成正式接线/部署。

- 原origin测试实际为**19/19**（报告文字有11/18的遗留），exit0。
- 统筹`r6eb-origin-review.py`原失败的同一9项现在**9/9、exit0**，未修改QA来迎合实现：
  plain opener在初始请求前被拒，未登记服务命中0；实际browser_login相对form action成功POST，
  恶意action不发请求；空userinfo两例被拒；IPv6/默认端口与CookieJar域/路径/Secure约束均保持。
- Client内部实际OIDC/admin/Bob/Erin/legacy调用已统一用checked opener；不是仅给默认路径加标记。
  Python内部标记用于避免意外传入无约束opener，不把它当作抵抗可任意修改进程的恶意代码的边界。
- 真实auth5_oidc原49/49、统筹独立9/9、exit0；四凭据/UUID、同账号转换、Lab回跳和拒绝未知身份
  都保持。按B要求跑了这一次受影响登录回归，没有重跑workspace/Go/Portal/A清理全套。

证据：`target/review-round6-auth-finish/b-origins-50ee7878/review.json`、
`target/review-round6-auth-finish/auth5-0aca4953/review.json`，两者源码SHA一致：
`3476d4766fd734b457e10da76f45548c81c252e5deaff5f6393929bea0367ad5`。
边界测试无外部请求；真实协议仍是回环HTTP，不代表浏览器/TLS/网关验收。

下一批只由原W2按`docs/coordination/workers/R6E-W2-C1-migration.md`完成原C范围的第一部分：
迁移前已有真实workspace/build/非空参数及Home/binding，再证明旧空email元数据映射与官方OIDC
转换保持整个关联链；C2剩余写权限对照稍后单独派，避免大批任务重复遗漏。
不新增worker或分支，A/B关闭不返工；root/集群写/真实库/已有Keycloak/网关/NFS/配额/部署切流
未执行，4190保留。此前单纯静态Home/无workspace的E5证明不扩大为C1已通过。

## 前次记录（d6588d2，历史）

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
