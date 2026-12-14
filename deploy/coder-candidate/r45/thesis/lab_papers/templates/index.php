<?php /** @var array $_ */ ?>
<!DOCTYPE html><html><head><meta charset="utf-8"><title>论文归档</title></head><body>
<h1>论文归档</h1><p>毕业论文和已发表的小论文均可提交；只有教师确认后才会进入归档接收目录。</p>
<?php if ($_['msg']): ?><p><strong><?php p($_['msg']); ?></strong></p><?php endif; ?>
<?php if ($_['student']): ?>
<h2>提交论文</h2><form method="post" action="<?php p($_['url_submit']); ?>" enctype="multipart/form-data">
<input type="hidden" name="requesttoken" value="<?php p($_['requesttoken']); ?>">
标题 <input name="title" required> 类别 <select name="category"><option value="thesis">毕业论文</option><option value="journal">期刊论文</option><option value="conference">会议论文</option><option value="other">其他论文</option></select><br>
正文 <textarea name="body"></textarea><br>发表信息 <input name="publication"> DOI <input name="doi"><br>附件 <input type="file" name="attachment" required><br><button>提交论文</button></form>
<?php endif; ?>
<h2>我的论文 / 待归档论文</h2><ul>
<?php $cats=['thesis'=>'毕业论文','journal'=>'期刊论文','conference'=>'会议论文','other'=>'其他论文']; ?>
<?php foreach ($_['papers'] as $p): ?>
<li><strong><?php p($p['title']); ?></strong> [<?php p($cats[$p['category']]??$p['category']); ?>] — <?php p($_['teacher']?($p['owner_id']??''):'本人'); ?>
提交时间 <?php p($p['created_at']); ?>
状态 <?php p(($p['state']??'PENDING')==='QUEUED_FOR_WATCHER'?'已交给 watcher，尚未完成最终归档':'待教师确认'); ?>
<a href="<?php p($p['file_url']); ?>">下载附件</a>
<?php if ($_['teacher'] && ($p['state']??'PENDING')!=='QUEUED_FOR_WATCHER'): ?><form method="post" action="<?php p($p['confirm_url']); ?>"><input type="hidden" name="requesttoken" value="<?php p($_['requesttoken']); ?>"><button>确认归档</button></form><?php endif; ?>
</li><?php endforeach; ?></ul>
</body></html>
