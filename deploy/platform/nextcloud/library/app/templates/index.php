<?php
script('lab_library', 'r59/library');
style('lab_library', 'r59/library');
$allowed = $_['allowed'] ? '1' : '0';
?>
<div id="lab-library-app" data-library="<?php p($_['library']); ?>" data-allowed="<?php p($allowed); ?>" data-title="<?php p($_['title']); ?>">
  <div class="ll-wrap">
    <div class="ll-head">
      <div class="ll-title">
        <h2><?php p($_['title']); ?></h2>
        <?php if ($_['allowed']): ?>
          <p>自动发布到实验室，同名文件不覆盖。</p>
        <?php endif; ?>
      </div>
      <?php if ($_['allowed']): ?>
        <div class="ll-actions">
          <input id="lab-library-file" type="file" multiple hidden>
          <input id="lab-library-folder" type="file" webkitdirectory multiple hidden>
          <button id="lab-library-upload" class="primary" type="button" disabled>
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 16V3m-6 6 6-6 6 6M4 15v3a3 3 0 0 0 3 3h10a3 3 0 0 0 3-3v-3"/></svg>
            上传资料
          </button>
          <button id="lab-library-upload-folder" type="button" disabled>上传文件夹</button>
        </div>
      <?php endif; ?>
    </div>
    <?php if (!$_['allowed']): ?>
      <p id="lab-library-denied">当前账号没有公共库权限。</p>
    <?php else: ?>
      <div class="ll-tools">
        <nav id="lab-library-breadcrumb" aria-label="当前目录"></nav>
        <details id="lab-library-destination">
          <summary>上传到子目录</summary>
          <label for="lab-library-subdir">子目录</label>
          <input id="lab-library-subdir" type="text" placeholder="例如 project/v1" autocomplete="off">
        </details>
        <a id="lab-library-files" hidden>在文件中查看<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 6h10v10M6 18 18 6"/></svg></a>
      </div>
      <p id="lab-library-error" role="alert" hidden></p>
      <section id="lab-library-queue" hidden aria-label="上传进度">
        <div class="ll-bar">
          <h3 id="lab-library-counts" aria-live="polite"></h3>
          <button type="button" id="lab-library-clear" hidden>清除已发布记录</button>
        </div>
        <div id="lab-library-results"></div>
      </section>
      <div class="ll-bar" id="lab-library-browser">
        <h3 id="lab-library-size"></h3>
        <input id="lab-library-search" type="search" placeholder="搜索当前目录" aria-label="搜索当前目录" autocomplete="off">
        <button type="button" id="lab-library-refresh" aria-label="刷新目录" title="刷新目录">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 5v6h-6M20 11a8 8 0 1 0-1.6 6"/></svg>
        </button>
      </div>
      <div id="lab-library-status" role="status" aria-live="polite">正在读取目录…</div>
      <table id="lab-library-list" aria-label="当前目录中的文件" hidden>
        <thead><tr><th scope="col">名称</th><th scope="col">大小</th><th scope="col">操作</th></tr></thead>
        <tbody></tbody>
      </table>
      <button id="lab-library-more" type="button" hidden>显示更多</button>
      <div id="lab-library-empty" hidden>
        <svg viewBox="0 0 88 74" aria-hidden="true">
          <path fill="currentColor" opacity=".16" stroke="none" d="M9 23a6 6 0 0 1 6-6h20l9 8h28a6 6 0 0 1 6 6v25a6 6 0 0 1-6 6H15a6 6 0 0 1-6-6Z"/>
          <path d="M9 41V19q0-6 6-6h17l9 9h28q6 0 6 6v3M8 56l6-19q1-5 7-5h55q6 0 4 6l-6 20q-1 4-6 4H14q-6 0-6-6Z"/>
          <path d="M38 45l6-6 6 6m-6-6v15"/>
        </svg>
        <h3>此目录还没有文件</h3>
        <p>可以一次选择多个文件，也可以保留文件夹结构上传。</p>
      </div>
      <noscript>请启用 JavaScript 查看资料。</noscript>
    <?php endif; ?>
  </div>
</div>
