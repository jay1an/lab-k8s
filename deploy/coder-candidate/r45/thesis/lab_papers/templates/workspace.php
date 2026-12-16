<?php
/** @var array $_ */
use OCP\Util;
Util::addStyle('lab_papers', 'r46/workspace');
Util::addScript('lab_papers', 'r46/workspace');
?>
<div id="lab-papers-r46"
     data-api-base="<?php p((string)($_['apiBase'] ?? '')); ?>"
     data-request-token="<?php p((string)($_['requestToken'] ?? '')); ?>">
  <noscript>论文归档需要启用 JavaScript。请使用受支持的浏览器并刷新页面；不会绕过权限检查。</noscript>
</div>
