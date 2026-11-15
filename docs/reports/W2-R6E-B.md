# W2 R6E-B：实验客户端来源、跳转与 Cookie 边界

分支 `worker/w2-round6-auth-evidence`，起点 `14cfcb7`。仅回环协议实验，不是浏览器/TLS/
生产接线；不读真实账号/Secret，无 root/集群写。

## B1 精确来源集合

- `Origins` 登记每次运行 Coder 与 Keycloak 的 `(scheme, host, port)`；默认端口归一，
  IPv6 由 `urlsplit` hostname/port 处理。
- 拒绝：`file/data/ftp`、userinfo、空/无 host、未登记 host 或端口。
- 初始请求、HTML form action（`urljoin` 后）、每个 redirect 目标都在发出请求前检查；
  自建 `CheckedRedirect` 在 urllib 解析出绝对目标后检查，不依赖最终 URL。
- `HTTPError` 返回异常的 `.url`，不用起始 URL 冒充最终回调。
- 重启同端口保留已登记 origin；未登记的其他 loopback 端口同样拒绝。

## B2 Cookie

- 删除“把整个 CookieJar 拼成 Header”的路径，改用标准 CookieJar + CookieProcessor。
- Keycloak start-dev 的 restart cookie 在 HTTP 下带 Secure；新增 `LocalCookiePolicy`：
  仅对本次已登记的 HTTP origin 且仅 `AUTH_SESSION_ID/KC_AUTH_SESSION_HASH/KC_RESTART`
  三个 cookie 放宽 Secure 发送，其他 cookie/主机仍按默认策略。
- 未绕过 state/nonce/issuer/email_verified；日志与报告不含 code/state/token/Cookie。
- 0700 目录、0600 日志/结果、独立 `--global-config`/cache 保持。

## B3 负例（请求未发出）与正例

`auth5_origin_test.py`，11/11，exit 0：

| 用例 | 结果 |
| --- | --- |
| 外部初始 URL | 拒绝，requests=0 |
| 未登记 loopback 端口 | 拒绝，requests=0 |
| file scheme | 拒绝，requests=0 |
| userinfo | 拒绝，requests=0 |
| 恶意 form action（urljoin 后） | 拒绝，requests=0 |
| 外部 redirect | 拒绝，requests=1（只触达已登记 A） |
| 未登记端口 redirect | 拒绝，requests=1 |
| 协议相对 `//evil` redirect | 拒绝，requests=1 |
| A→B→evil 多跳 | 在 B 后拒绝，requests=2，未触达外部 |
| 相对 redirect | 允许，200，requests=2 |
| 重启 Cookie 策略 | 仅登记 HTTP 来源 + 三个 restart cookie 允许；其他 Secure/外部拒绝 |

真实正例（同一次 `auth5_oidc.py`，exit 0，49 项通过）：已绑定账号 OIDC 登录同 UUID、
`/lab/` 正常回跳、外部/协议相对回跳归一本地、`ALLOW_SIGNUPS=false` 未知身份不建号。

## 复现

```sh
python3 scripts/experiment/auth5_origin_test.py   # 11/11, exit 0
python3 scripts/experiment/auth5_oidc.py          # 49 cases, exit 0
```

## 边界

协议模拟仅覆盖 HTTP 层；未验证真实浏览器、TLS、生产网关。E1/E6 语义未改。
