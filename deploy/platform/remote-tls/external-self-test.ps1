param(
  [ValidateSet('off','on')][string]$Vpn = 'off',
  [string]$AppUrl = 'https://REPLACE-WORKSPACE--REPLACE-APP.apps.lab.apple1ab.site/',
  [string]$Out = "$env:USERPROFILE\Desktop\win-test-egress-$Vpn.json"
)
$ErrorActionPreference = 'Continue'
$result = [ordered]@{ host=$env:COMPUTERNAME; vpn=$Vpn; collected_at=(Get-Date).ToString('o'); dns_servers=@(); checks=[ordered]@{}; browser=@{}; isolation=@{} }
$result.dns_servers = Get-DnsClientServerAddress -AddressFamily IPv4 | Where-Object {$_.ServerAddresses} | ForEach-Object { [ordered]@{interface=$_.InterfaceAlias; servers=$_.ServerAddresses} }

function Invoke-HttpsCheck([string]$name, [string]$url) {
  $entry = [ordered]@{url=$url; dns=$null; tcp=$null; tls=$null; http=$null; error=$null}
  try {
    $req = [System.Net.HttpWebRequest]::Create($url)
    $req.Method = 'HEAD'; $req.Timeout = 10000; $req.AllowAutoRedirect = $false
    $req.ServerCertificateValidationCallback = { param($s,$cert,$chain,$errors) $script:lastTlsErrors = $errors; return ($errors -eq 'None') }
    $resp = $req.GetResponse()
    $entry.http = [int]$resp.StatusCode
    $entry.tls = [ordered]@{ subject=$req.ServicePoint.Certificate.Subject; issuer=$req.ServicePoint.Certificate.Issuer; expires=$req.ServicePoint.Certificate.GetExpirationDateString(); policy_errors="$script:lastTlsErrors" }
    $resp.Close()
  } catch [System.Net.WebException] {
    $entry.error = $_.Exception.Message
    if ($_.Exception.Response) { $entry.http = [int]$_.Exception.Response.StatusCode }
    if ($_.Exception.InnerException) { $entry.error = $_.Exception.InnerException.Message }
  } catch { $entry.error = $_.Exception.Message }
  $result.checks[$name] = $entry
}

foreach ($name in @('coder','idp')) {
  $hostname = if ($name -eq 'coder') {'coder.lab.apple1ab.site'} else {'idp.lab.apple1ab.site'}
  try { $result.checks["dns-$name"] = @(Resolve-DnsName $hostname -Type A -ErrorAction Stop | ForEach-Object {$_.IPAddress}) }
  catch { $result.checks["dns-$name"] = @("ERROR: $($_.Exception.Message)") }
  $path = if ($name -eq 'coder') {'/lab/'} else {'/realms/lab-candidate/.well-known/openid-configuration'}
  Invoke-HttpsCheck $name ("https://$hostname$path")
}
try { $result.checks['dns-app'] = @(Resolve-DnsName 'check.apps.lab.apple1ab.site' -Type A -ErrorAction Stop | ForEach-Object {$_.IPAddress}) }
catch { $result.checks['dns-app'] = @("ERROR: $($_.Exception.Message)") }
if ($AppUrl -notlike '*REPLACE*') { Invoke-HttpsCheck 'app' $AppUrl }

$result.checks['vpn_100_64_0_1'] = (Test-NetConnection -ComputerName 100.64.0.1 -Port 443 -WarningAction SilentlyContinue | Select-Object ComputerName,RemoteAddress,TcpTestSucceeded,PingSucceeded)
$result.checks['proxy'] = (netsh winhttp show proxy 2>&1 | Out-String)
$result.browser = [ordered]@{
  tested='MANUAL: complete after running with VPN off and on'
  login='pending'; logout='pending'; web_terminal='pending'; app='pending'
  expected='browser must show system-trusted TLS for coder/idp/app; login and logout return to new domain; terminal executes a command; app opens'
}
$result.isolation = [ordered]@{
  anonymous_admin_api='run: curl.exe -sS -o NUL -w "%{http_code}" https://coder.lab.apple1ab.site/api/v2/users  # expect 401/403'
  other_workspace='run: coder list --all; coder ssh <other-user-workspace>  # expect denied'
  nas='from approved workspace: curl -sS -m 5 http://192.168.1.201/  # expect blocked/timeout, never directory listing'
  note='do not use admin token, NAS credentials or another person account; record only status/result'
}
$result | ConvertTo-Json -Depth 8 | Set-Content -Encoding UTF8 $Out
Write-Host "wrote $Out"
