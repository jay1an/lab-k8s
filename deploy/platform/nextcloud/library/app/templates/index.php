<?php
script('lab_library', 'library');
style('lab_library', 'library');
$allowed = $_['allowed'] ? '1' : '0';
?>
<div id="lab-library-app" data-library="<?php p($_['library']); ?>" data-allowed="<?php p($allowed); ?>" data-title="<?php p($_['title']); ?>">
  <div class="lab-library-head">
    <h2><?php p($_['title']); ?></h2>
    <a class="button" href="../files/?dir=/<?php p($_['library']); ?>">在文件中查看</a>
  </div>
  <div class="lab-library-toolbar">
    <nav id="lab-library-breadcrumb" aria-label="目录路径"></nav>
    <label class="lab-library-subdir">目标子目录（可选） <input id="lab-library-subdir" type="text" placeholder="例如 project/v1" autocomplete="off"></label>
    <input id="lab-library-file" type="file" multiple hidden>
    <button id="lab-library-upload" class="primary" type="button" <?php if (!$_['allowed']) echo 'disabled'; ?>>上传资料</button>
  </div>
  <div id="lab-library-denied" <?php if ($_['allowed']) echo 'hidden'; ?>>当前账号没有公共库权限。请联系实验室管理员。</div>
  <div id="lab-library-results" aria-live="polite"></div>
  <table id="lab-library-list" class="lab-library-list">
    <thead><tr><th>名称</th><th>类型</th><th>操作</th></tr></thead>
    <tbody></tbody>
  </table>
  <div id="lab-library-status" class="lab-library-status" aria-live="polite"></div>
  <p class="lab-library-help">上传完成后系统自动校验并发布。同名文件会被拒绝并保留原件；成功发布前不会删除你的上传源。只允许发布到公共数据集或公共模型，其他目录不会公开。</p>
</div>
