# win-test 校外自测操作单（W1 R43）

用手机热点或任何非实验室网络；先关闭 VPN 跑一次，再接入既有 VPN 跑一次。两次都保存脚本输出，
并填写浏览器/终端结果。不要把 Cookie、token、密码或私钥粘贴到记录中。

## A. 未接 VPN

1. 确认 VPN 已断开，浏览器没有使用实验室代理。
2. 在 PowerShell 中粘贴：

```powershell
Set-Location $HOME\Desktop
powershell -ExecutionPolicy Bypass -File .\external-self-test.ps1 -Vpn off `
  -AppUrl 'https://<你的工作区前缀>.apps.lab.apple1ab.site/'
```

   把 `<你的工作区前缀>` 换成实际工作区应用 URL；没有应用时保留默认占位符，脚本会跳过 app。

3. 记录 PowerShell 输出的 `dns_servers`、三个 DNS 结果、`coder`/`idp`/`app` 的 `http` 与 `tls`、
   `vpn_100_64_0_1` 的 `TcpTestSucceeded/PingSucceeded`。预期（需现场确认）：
   - DNS：手机热点公共 DNS 应能解析三个新域；若失败记录实际 DNS 服务器。
   - TLS：系统信任下 `policy_errors=None`，证书 subject 为对应域名，issuer 为 Let's Encrypt。
   - HTTPS：`coder` 的 `/lab/` 200；`idp` discovery 200；app 200/登录跳转。
4. 浏览器手动验收：
   - 打开 `https://coder.lab.apple1ab.site/lab/`，完成普通学生登录；
   - 打开/启动一个自己的 CPU 工作区，网页终端执行 `pwd; id`，记录输出；
   - 打开实际工作区应用（至少一个）并确认 HTTPS 锁标识；
   - 点击退出，确认回到新域登录页，再登录一次确认会话失效/重建。
5. 隔离（普通学生权限，勿用管理员 token）：
   - `curl.exe -sS -o NUL -w "%{http_code}" https://coder.lab.apple1ab.site/api/v2/users`
     预期 401/403；
   - 在本人工作区执行 `coder list --all`，尝试 `coder ssh <其他用户工作区>`，预期拒绝；
   - 在本人工作区访问 NAS（`http://192.168.1.201/`）预期被拒绝/超时，不能出现目录。
6. 将结果填写到脚本输出的 `browser` 字段（login/logout/web_terminal/app 改为 pass/fail + 备注）。

## B. 接入既有 VPN

1. 保持同一浏览器；连接 VPN，确认 `100.64.0.1` 可达（脚本的 `vpn_100_64_0_1`）。
2. 重新执行：

```powershell
powershell -ExecutionPolicy Bypass -File .\external-self-test.ps1 -Vpn on `
  -AppUrl 'https://<同一个工作区前缀>.apps.lab.apple1ab.site/'
```

3. 重复 A 的浏览器/终端/应用/隔离检查；特别记录 DNS 服务器是否变为 VPN 的 split DNS，
   以及 `100.64.0.1` 的 TCP/Ping 是否与 A 不同。
4. 若 VPN 下应用可用而未接 VPN 不可用，分别记录是 DNS 失败、TCP 超时、TLS 握手失败还是
   HTTP 401/403；不要只写“打不开”。

## C. 判定

- `coder.lab.apple1ab.site`：主站/登录。
- `idp.lab.apple1ab.site`：IdP discovery/登录。
- `*.apps.lab.apple1ab.site`：工作区应用；app 的 HTTPS/认证结果才算应用通过。
- `100.64.0.1` 仅是 VPN 路径连通性，不等于 Coder/应用已可用。
- 校外未接 VPN 与 VPN 两种状态分别判定；不能把 VPN 成功当作公开入口成功。
