param(
  [ValidateSet('off','on')][string]$Vpn = 'off',
  [string]$AppUrl,
  [string]$Out = (Join-Path ([Environment]::GetFolderPath('Desktop')) "win-test-egress-$Vpn.json")
)
$ErrorActionPreference = 'Stop'
$null = Get-Command curl.exe -CommandType Application
[uri]$app = $null
if ($AppUrl) {
  if (-not [uri]::TryCreate($AppUrl, [UriKind]::Absolute, [ref]$app) -or
      $app.Scheme -ne 'https' -or $app.Port -ne 443 -or
      $app.DnsSafeHost -notmatch '^[a-z0-9][a-z0-9-]*\.apps\.lab\.apple1ab\.site$' -or
      $app.UserInfo -or $app.Query -or $app.Fragment -or $app.AbsolutePath -ne '/') {
    throw 'Provide an HTTPS workspace app origin ending in /, without login parameters.'
  }
}

$result = [ordered]@{
  host = $env:COMPUTERNAME; vpn = $Vpn; collected_at = (Get-Date).ToString('o')
  dns_servers = @(Get-DnsClientServerAddress | Where-Object {$_.ServerAddresses} |
    ForEach-Object { [ordered]@{interface=$_.InterfaceAlias; family=$_.AddressFamily; servers=$_.ServerAddresses} })
  checks = [ordered]@{}
}

function Invoke-HttpsCheck([string]$name, [uri]$url) {
  $entry = [ordered]@{url=$url.AbsoluteUri; dns=@(); curl_exit=$null; tls_verified=$false; http=$null}
  try {
    $entry.dns = @(Resolve-DnsName $url.DnsSafeHost -Type A -ErrorAction Stop |
      Where-Object {$_.IPAddress} | ForEach-Object {$_.IPAddress})
  } catch {
    $entry.dns_error = $_.Exception.Message
  }
  # GET matches the browser endpoints. Keep system TLS checks and record
  # HTTP errors separately from curl's DNS, TCP and TLS errors.
  $stats = & curl.exe -q --silent --noproxy '*' --connect-timeout 5 --max-time 12 `
    --output NUL --write-out '%{http_code} %{ssl_verify_result}' $url.AbsoluteUri
  $entry.curl_exit = $LASTEXITCODE
  if ($stats -match '^(\d{3})\s+(\d+)$') {
    $entry.http = [int]$Matches[1]
    $entry.tls_verified = ($entry.curl_exit -eq 0 -and $entry.http -gt 0 -and $Matches[2] -eq '0')
  }
  $result.checks[$name] = $entry
}

Invoke-HttpsCheck 'coder' 'https://coder.lab.apple1ab.site/lab/'
Invoke-HttpsCheck 'idp' 'https://idp.lab.apple1ab.site/realms/lab-candidate/.well-known/openid-configuration'
if ($null -ne $app) {
  Invoke-HttpsCheck 'app' $app
} else {
  $result.checks['app'] = @{status='pending'; reason='No test application origin supplied'}
}
$result.checks['vpn_100_64_0_1'] = (Test-NetConnection -ComputerName 100.64.0.1 -Port 443 -WarningAction SilentlyContinue |
  Select-Object ComputerName,RemoteAddress,TcpTestSucceeded,PingSucceeded)
$result.browser = [ordered]@{login='pending'; logout='pending'; web_terminal='pending'; app='pending'}
$result.isolation = [ordered]@{other_workspace='pending'; management='pending'; nas='pending'}
$result | ConvertTo-Json -Depth 8 | Set-Content -Encoding UTF8 -LiteralPath $Out
Write-Host "wrote $Out"
