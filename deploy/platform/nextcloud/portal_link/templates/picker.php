<?php
$enhanced = isset($_['drives']);
script('portal_link', $enhanced ? 'r258/picker' : 'r71/picker');
style('portal_link', 'r71/picker');
if ($enhanced) {
    style('portal_link', 'r258/picker');
}
?>
<div id="lab-picker" data-purpose="<?php p($_['purpose']); ?>" data-ticket="<?php p($_['ticket']); ?>"
     data-drive="<?php p($_['drive'] ?? 'exchange'); ?>">
  <div class="pick-body">
    <header>
      <h2><?php p($_['purpose'] === 'project' ? '选择训练项目' : '选择数据目录'); ?></h2>
      <button type="button" id="pick-cancel">取消</button>
    </header>
    <?php if ($enhanced): ?>
      <div class="pick-drives" role="group" aria-label="文件位置">
        <?php foreach ($_['drives'] as $key => $text): ?>
          <button type="button" data-drive="<?php p($key); ?>"><?php p($text); ?></button>
        <?php endforeach; ?>
      </div>
    <?php elseif ($_['switchable'] ?? false): ?>
      <div class="pick-drives" role="group" aria-label="文件位置">
        <button type="button" data-drive="projects">我的项目</button>
        <button type="button" data-drive="exchange">我的实验文件</button>
      </div>
    <?php endif; ?>
    <div class="pick-tools">
      <nav id="pick-path" aria-label="文件夹路径"></nav>
      <button type="button" id="pick-reload" aria-label="刷新目录" title="刷新目录">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 11a8 8 0 1 0-2 7M20 4v7h-7"/></svg>
      </button>
      <input type="search" aria-label="搜索当前目录" placeholder="搜索当前目录" id="pick-search" maxlength="80" autocomplete="off" />
    </div>
    <?php if ($enhanced && $_['purpose'] === 'project'): ?>
      <label id="pick-root-field" hidden>项目根目录
        <select id="pick-root" aria-label="项目根目录"></select>
      </label>
    <?php endif; ?>
    <div id="pick-list" aria-label="<?php p(($_['drive'] ?? '') === 'projects' ? '我的项目' : '我的实验文件'); ?>" role="group"></div>
    <button type="button" id="pick-more" hidden>显示更多</button>
    <p id="pick-state" role="status" aria-live="polite"></p>
    <footer>
      <a id="pick-files" href="#" target="_blank" rel="noopener noreferrer">去网盘上传</a>
      <button type="button" id="pick-select" class="primary" disabled>选择此文件夹</button>
    </footer>
  </div>
</div>
