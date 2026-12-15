<?php /** @var array $_ */ ?>
<!DOCTYPE html><html><head><meta charset="utf-8"><title>论文归档</title></head><body>
<h1>论文归档</h1><p>按发表年份管理已发表的小论文；只有教师确认后才会进入归档接收目录。</p>
<?php if ($_['msg']): ?><p><strong><?php p($_['msg']); ?></strong></p><?php endif; ?>
<?php if ($_['student']): ?>
<h2>提交论文</h2><form method="post" action="<?php p($_['url_submit']); ?>" enctype="multipart/form-data">
<input type="hidden" name="requesttoken" value="<?php p($_['requesttoken']); ?>">
标题 <input name="title" required> 发表年份 <input name="year" type="number" min="1" max="<?php p($_['default_year']); ?>" value="<?php p($_['default_year']); ?>" required><br>
正文 <textarea name="body"></textarea><br>发表信息 <input name="publication"> DOI <input name="doi"><br>附件 <input type="file" name="attachment" required><br><button>提交论文</button></form>
<?php endif; ?>
<h2>我的论文 / 待归档论文</h2>
<p>年份筛选：<a href="<?php p($_['url_all']); ?>">全部年份</a>
<?php foreach ($_['year_links'] as $yl): ?> <a href="<?php p($yl['url']); ?>"><?php p($yl['year']); ?> (<?php p($yl['count']); ?>)</a><?php endforeach; ?>
<?php if ($_['selected_year']): ?> <strong>当前：<?php p($_['selected_year']); ?></strong><?php endif; ?></p>
<ul>
<?php $last=null; $cats=[]; ?>
<?php foreach ($_['papers'] as $p): ?>
<?php if ($last!==$p['year_label']): ?><li><strong>[<?php p($p['year_label']); ?>]</strong></li><?php $last=$p['year_label']; endif; ?>
<li><strong><?php p($p['title']); ?></strong> — 提交人 <?php p($p['owner_name']); ?>；提交时间 <?php p($p['created_at']); ?>
状态 <?php if (($p['state']??'PENDING')!=='QUEUED_FOR_WATCHER') { p('待教师确认'); } elseif (($p['receipt_status']??'none')==='ok') { p('已归档'); } elseif (($p['receipt_status']??'none')==='invalid') { p('归档结果待核实'); } else { p('已交付，尚未完成最终归档'); } ?><?php if (($p['receipt_status']??'none')==='ok'): ?>（归档时间 <?php p($p['archived_at']); ?>）<?php endif; ?>
<a href="<?php p($p['file_url']); ?>">下载附件</a>
<?php if ($_['teacher'] && ($p['state']??'PENDING')!=='QUEUED_FOR_WATCHER'): ?><form method="post" action="<?php p($p['confirm_url']); ?>"><input type="hidden" name="requesttoken" value="<?php p($_['requesttoken']); ?>"><button>确认归档</button></form><?php endif; ?>
</li><?php endforeach; ?></ul>
</body></html>
