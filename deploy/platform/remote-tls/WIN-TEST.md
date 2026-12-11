# win-test 校外自测操作单（W1 R43）

将 `external-self-test.ps1` 放到桌面。在手机热点等校外网络，先关闭 VPN，再接入既有 VPN。使用同一测试账号和工作区。记录结果时保留状态、时间和脱敏错误。

## A. VPN 关闭

在 PowerShell 运行以下命令。将应用地址设置为自己的测试应用根地址。没有试验应用时保留空值。

```powershell
Set-Location ([Environment]::GetFolderPath('Desktop'))
$app = ''
powershell -NoProfile -File .\external-self-test.ps1 -Vpn off -AppUrl $app
```

未接 VPN 是访问范围的对照。记录实际解析结果和最早失败的层级。若此时出现可用的公网入口，记录实际地址和访问行为供统筹核对。

## B. VPN 已连接

```powershell
powershell -NoProfile -File .\external-self-test.ps1 -Vpn on -AppUrl $app
```

- 核对脚本中 `dns`、`curl_exit`、`tls_verified` 与 `http`。门户和 OIDC discovery 预期 HTTP 200，已启动的测试应用可返回登录跳转。VPN 的 `100.64.0.1` 单独记录，应用可用性以实际工作区访问为准。
- 浏览器用普通测试成员登录门户，打开自己的测试工作区，在网页终端运行 `pwd; id`，打开一个实际应用，确认退出和再次登录。记录浏览器是否通过系统证书链校验。
- 使用普通测试身份检查已指定的管理端点及隔离试验工作区。工作区访问 NAS 管理端点应保持原有拒绝边界，已批准的只读挂载应继续可用。记录 HTTP 拒绝、连接超时或意外到达。隔离试验目标由统筹提供。
- 保存桌面的 VPN off/on 两份 JSON 和浏览器结果。若要分享代理、DNS 或错误信息，先检查其中的个人或凭据内容。

校外浏览器、工作区启停和应用验收由用户与统筹完成。
