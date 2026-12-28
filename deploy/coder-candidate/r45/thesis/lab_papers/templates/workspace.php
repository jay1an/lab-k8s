<?php
/** @var array $_ */
use OCA\LabPapers\WorkspaceAssets;
use OCP\IURLGenerator;
use OCP\Server;

WorkspaceAssets::register(Server::get(IURLGenerator::class), $_['cspNonce']);
?>
<div id="lab-papers-r46"
     data-api-base="<?php p((string)($_['apiBase'] ?? '')); ?>"
     data-request-token="<?php p((string)($_['requestToken'] ?? '')); ?>">
  <noscript>论文归档需要启用 JavaScript。请使用受支持的浏览器并刷新页面；不会绕过权限检查。</noscript>
</div>
