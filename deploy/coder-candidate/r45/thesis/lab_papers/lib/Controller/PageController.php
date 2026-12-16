<?php
declare(strict_types=1);
namespace OCA\LabPapers\Controller;

use OC\Security\CSRF\CsrfTokenManager;
use OCP\AppFramework\Controller;
use OCP\AppFramework\Http\DataDownloadResponse;
use OCP\AppFramework\Http\JSONResponse;
use OCP\AppFramework\Http\Response;
use OCP\AppFramework\Http\TemplateResponse;
use OCP\AppFramework\Http\Attribute\NoAdminRequired;
use OCP\AppFramework\Http\Attribute\NoCSRFRequired;
use OCP\IConfig;
use OCP\IRequest;
use OCP\IURLGenerator;
use OCP\IUserManager;
use OCP\IUserSession;
use OCP\IGroupManager;

class PageController extends Controller {
    public function __construct(string $appName, IRequest $request, private IUserSession $users,
        private IGroupManager $groups, private IConfig $config, private IURLGenerator $url,
        private IUserManager $userManager, private CsrfTokenManager $csrf) { parent::__construct($appName, $request); }
    private function uid(): ?string { $u=$this->users->getUser(); return $u?->getUID(); }
    private function gid(string $path): string { $pid=getenv('LAB_PAPERS_PROVIDER_ID') ?: '1'; return hash('sha256', $pid.'_0_'.$path); }
    private function student(): bool { return $this->uid()!==null && $this->groups->isInGroup($this->uid(), $this->gid('/lab-students')); }
    private function teacher(): bool { return $this->uid()!==null && $this->groups->isInGroup($this->uid(), $this->gid('/lab-teachers')); }
    private function root(): string { return rtrim((string)$this->config->getSystemValue('datadirectory',''),'/').'/lab_papers'; }
    private function readPaper(string $id): ?array {
        if (!preg_match('/^[a-f0-9]{24}$/',$id)) return null;
        $x=json_decode((string)@file_get_contents($this->root().'/papers/'.$id.'.json'),true);
        return is_array($x)?$x:null;
    }
    private function writePaper(array $p): void {
        $dir=$this->root().'/papers'; @mkdir($dir,0770,true); $f=$dir.'/'.$p['id'].'.json'; $t=$f.'.tmp';
        if (file_put_contents($t,json_encode($p,JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES),LOCK_EX)===false) throw new \RuntimeException('metadata write failed');
        if (!rename($t,$f)) throw new \RuntimeException('metadata rename failed');
    }
    private function papers(): array {
        $out=[]; foreach (glob($this->root().'/papers/*.json') ?: [] as $f) { $x=json_decode((string)file_get_contents($f),true); if (is_array($x)) $out[]=$x; }
        return $out;
    }
    private function ownerName(string $uid): string {
        $u=$this->userManager->get($uid);
        if ($u && $u->getDisplayName()!=='') return $u->getDisplayName();
        return '账号不可用';
    }
    private function receipt(array $meta): array {
        $root=trim((string)$this->config->getAppValue('lab_papers','receipt_root',''));
        if ($root==='' ) return ['status'=>'none'];
        if ($root[0]!=='/' || is_link($root)) return ['status'=>'invalid'];
        $dir=realpath($root); $id=(string)($meta['id']??'');
        if ($dir===false || !is_dir($dir) || !preg_match('/^[a-f0-9]{24}$/',$id)) return ['status'=>'invalid'];
        $file=$dir.'/'.$id.'.json';
        if (is_link($file)) return ['status'=>'invalid'];
        if (!file_exists($file)) return ['status'=>'none'];
        if (!is_file($file) || filesize($file)>16384) return ['status'=>'invalid'];
        $raw=file_get_contents($file); if ($raw===false || strlen($raw)>16384) return ['status'=>'invalid'];
        $r=json_decode($raw,true);
        if (!is_array($r) || ($r['version']??null)!==1 || ($r['state']??null)!=='ARCHIVED'
            || !is_int($r['year']??null) || !is_string($r['submission_id']??null)
            || !is_string($r['owner_id']??null) || !is_string($r['sha256']??null)
            || !is_string($r['archived_at']??null)) return ['status'=>'invalid'];
        if ($r['submission_id']!==$id || (string)($r['owner_id']??'')!==(string)($meta['owner_id']??'')
            || ($meta['year']??null)===null || $r['year']!==(int)$meta['year']
            || !preg_match('/^[a-f0-9]{64}$/',$r['sha256']) || $r['sha256']!==(string)($meta['sha256']??'')
            || !preg_match('/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/',$r['archived_at'])) return ['status'=>'invalid'];
        $dt=\DateTimeImmutable::createFromFormat('!Y-m-d\TH:i:s\Z',$r['archived_at'],new \DateTimeZone('UTC'));
        if ($dt===false || $dt->format('Y-m-d\TH:i:s\Z')!==$r['archived_at']) return ['status'=>'invalid'];
        return ['status'=>'ok','archived_at'=>$r['archived_at']];
    }
    private function render(string $msg='', int $status=200): TemplateResponse {
        $uid=$this->uid(); $teacher=$this->teacher(); $student=$this->student(); $papers=[]; $years=[]; $selected='';
        $reqYear=(string)$this->request->getParam('year','');
        if (preg_match('/^\d{4}$/',$reqYear) && (int)$reqYear<= (int)gmdate('Y')) $selected=$reqYear;
        if ($teacher || $student) {
            foreach ($this->papers() as $p) {
                if (!$teacher && ($uid===null || ($p['owner_id']??'')!==$uid)) continue;
                $y=isset($p['year']) && preg_match('/^\d{4}$/',(string)$p['year']) ? (int)$p['year'] : null;
                $p['year_value']=$y;
                $p['year_label']=$y===null?'年份待核实':(string)$y;
                $p['owner_name']=$teacher?$this->ownerName((string)($p['owner_id']??'')):'本人';
                $p['file_url']=$this->url->linkToRoute('lab_papers.page.file',['id'=>$p['id']]);
                $p['confirm_url']=$this->url->linkToRoute('lab_papers.page.confirm',['id'=>$p['id']]);
                $p['receipt_status']='none'; $p['archived_at']='';
                if (($p['state']??'PENDING')==='QUEUED_FOR_WATCHER') {
                    $rr=$this->receipt($p); $p['receipt_status']=$rr['status']; $p['archived_at']=$rr['archived_at']??'';
                }
                if ($y!==null) $years[$y]=($years[$y]??0)+1;
                if ($selected==='' || ($y!==null && (string)$y===$selected)) $papers[]=$p;
            }
            usort($papers,function($a,$b){
                $ya=$a['year_value']; $yb=$b['year_value'];
                if ($ya!==$yb) { if ($ya===null) return 1; if ($yb===null) return -1; return $yb<=>$ya; }
                return strcmp((string)($b['created_at']??''),(string)($a['created_at']??''));
            });
            krsort($years);
        }
        $year_links=[]; foreach ($years as $y=>$n) $year_links[]=['year'=>$y,'count'=>$n,'url'=>$this->url->linkToRoute('lab_papers.page.index',['year'=>$y])];
        $params=['papers'=>$papers,'teacher'=>$teacher,'student'=>$student,'msg'=>$msg,
            'requesttoken'=>$this->csrf->getToken()->getEncryptedValue(),
            'url_submit'=>$this->url->linkToRoute('lab_papers.page.submit'),
            'url_all'=>$this->url->linkToRoute('lab_papers.page.index'),
            'year_links'=>$year_links,'selected_year'=>$selected,
            'default_year'=>gmdate('Y'),'unknown_years'=>0];
        foreach ($papers as $p) if ($p['year_value']===null) $params['unknown_years']++;
        return new TemplateResponse('lab_papers','index',$params,'user',$status);
    }
    private function v2Enabled(): bool { return in_array(strtolower((string)$this->config->getAppValue('lab_papers','v2_enabled','false')),['1','true','yes'],true); }
    private function hasWorkspace(): bool { return $this->v2Enabled() && is_file(__DIR__.'/../../templates/workspace.php'); }
    private function workspacePage(): TemplateResponse {
        $base=$this->url->linkToRoute('lab_papers.v2.me'); if (str_ends_with($base,'/me')) $base=substr($base,0,-3);
        $token=$this->csrf->getToken()->getEncryptedValue();
        return new TemplateResponse('lab_papers','workspace',['apiBase'=>$base,'requestToken'=>$token,'requesttoken'=>$token],'user');
    }
    #[NoAdminRequired]
    #[NoCSRFRequired]
    public function index(): TemplateResponse {
        if ($this->hasWorkspace()) { if ($this->uid()===null) return $this->render('请先登录',403); return $this->workspacePage(); }
        if (!$this->student() && !$this->teacher()) return $this->render('当前账号没有论文归档权限',403);
        return $this->render();
    }
    #[NoAdminRequired]
    #[NoCSRFRequired]
    public function workspace(): TemplateResponse {
        if ($this->uid()===null) return $this->render('请先登录',403);
        if (!$this->hasWorkspace()) return $this->render('论文工作区模板尚未启用',503);
        return $this->workspacePage();
    }
    #[NoAdminRequired]
    #[NoCSRFRequired]
    public function legacy(): TemplateResponse {
        if (!$this->student() && !$this->teacher()) return $this->render('当前账号没有论文归档权限',403);
        return $this->render();
    }
    #[NoAdminRequired]
    public function submit(string $title='', string $year='', string $body='', string $publication='', string $doi=''): TemplateResponse {
        if ($this->v2Enabled()) return $this->render('旧接口已停用，请使用新论文工作流',403);
        $uid=$this->uid();
        if (!$uid || !$this->student()) return $this->render('只有学生组可以提交论文',403);
        $year=trim($year);
        if (!preg_match('/^\d{4}$/',$year) || (int)$year<1 || (int)$year>(int)gmdate('Y')) return $this->render('发表年份必须是四位有效公历年，且不能晚于当年',400);
        if (trim($title)==='') return $this->render('标题必填',400);
        $c=$this->request->getUploadedFile('attachment');
        if (!$c || ($c['error']??UPLOAD_ERR_NO_FILE)!==UPLOAD_ERR_OK) return $this->render('请选择附件',400);
        $name=basename((string)$c['name']);
        if ($name==='' || $name==='MANIFEST.json') return $this->render('MANIFEST.json 是保留名，请改名',409);
        $id=bin2hex(random_bytes(12)); $files=$this->root().'/files/'.$id; @mkdir($files,0770,true);
        $dst=$files.'/'.$name;
        if (!move_uploaded_file((string)$c['tmp_name'],$dst)) return $this->render('附件保存失败',500);
        $meta=['id'=>$id,'owner_id'=>$uid,'title'=>trim($title),'year'=>(int)$year,'body'=>trim($body),
            'publication'=>trim($publication),'doi'=>trim($doi),'attachment'=>$name,'sha256'=>hash_file('sha256',$dst),
            'bytes'=>filesize($dst),'created_at'=>gmdate('c'),'state'=>'PENDING'];
        $this->writePaper($meta);
        return $this->render('提交成功，等待教师确认',200);
    }
    #[NoAdminRequired]
    public function confirm(string $id): TemplateResponse {
        if ($this->v2Enabled()) return $this->render('旧接口已停用，请使用新论文工作流',403);
        if (!$this->teacher()) return $this->render('只有教师组可以确认归档',403);
        $lock=$this->root().'/locks/'.$id.'.lock'; @mkdir(dirname($lock),0770,true);
        $lf=fopen($lock,'c'); if (!$lf || !flock($lf,LOCK_EX)) return $this->render('归档锁定失败，可重试',503);
        try {
            $meta=$this->readPaper($id); if (!$meta) return $this->render('论文不存在',404);
            if (($meta['state']??'PENDING')==='QUEUED_FOR_WATCHER') return $this->render('该论文已交付归档队列，重复确认不重复入队',200);
            $src=$this->root().'/files/'.$id.'/'.$meta['attachment'];
            if (!is_file($src) || hash_file('sha256',$src)!==$meta['sha256']) return $this->render('附件摘要不一致，未归档',409);
            $receive=getenv('LAB_PAPERS_RECEIVE') ?: ($this->root().'/archive-receive'); $dest=$receive.'/'.$id;
            $manifest=['submission_id'=>$id,'owner_id'=>$meta['owner_id'],'title'=>$meta['title'],'year'=>$meta['year']??null,
                'body'=>$meta['body']??'','publication'=>$meta['publication']??'','doi'=>$meta['doi']??'',
                'files'=>[['name'=>$meta['attachment'],'sha256'=>$meta['sha256']]],'archived_by'=>$this->uid(),
                'state'=>'QUEUED_FOR_WATCHER','immutable_submission'=>false];
            $payload=json_encode($manifest,JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES);
            if (is_dir($dest)) {
                $old=json_decode((string)@file_get_contents($dest.'/MANIFEST.json'),true);
                if (!is_array($old) || ($old['state']??'')!=='QUEUED_FOR_WATCHER') return $this->render('已有接收批次的清单不完整，状态待核实，保留原件',409);
                $sameMeta = ($old['submission_id']??null)===$id && (string)($old['owner_id']??'')===(string)($meta['owner_id']??'')
                    && (string)($old['title']??'')===(string)($meta['title']??'')
                    && (string)($old['year']??'')===(string)($meta['year']??'')
                    && (string)($old['body']??'')===(string)($meta['body']??'')
                    && (string)($old['publication']??'')===(string)($meta['publication']??'')
                    && (string)($old['doi']??'')===(string)($meta['doi']??'');
                $files=$old['files']??null;
                if (!$sameMeta || !is_array($files) || count($files)!==1) return $this->render('已有接收批次与论文记录不一致，状态待核实，保留原件',409);
                $f=$files[0]; $fname=(string)($f['name']??''); $fsha=(string)($f['sha256']??'');
                if ($fname!==$meta['attachment'] || $fname==='' || basename($fname)!==$fname || $fname==='MANIFEST.json' || $fsha!==(string)($meta['sha256']??'')) return $this->render('已有接收批次文件描述不一致，状态待核实，保留原件',409);
                $recvFile=$dest.'/'.$fname;
                if (is_link($recvFile) || !is_file($recvFile) || filesize($recvFile)!==(int)($meta['bytes']??-1)
                    || hash_file('sha256',$recvFile)!==(string)$meta['sha256']) return $this->render('已有接收批次附件缺失、残缺或摘要不一致，状态待核实，保留原件',409);
                $meta['state']='QUEUED_FOR_WATCHER';
                $meta['archived_by']=$old['archived_by']??($meta['archived_by']??null);
                $meta['delivered_at']=$meta['delivered_at']??gmdate('c'); $meta['batch_dir']=$id; $this->writePaper($meta);
                return $this->render('该论文已交付归档队列，重复确认不重复入队',200);
            }
            @mkdir($receive,0770,true); $stage=dirname($receive).'/.lab-papers-staging'; @mkdir($stage,0770,true);
            $tmp=$stage.'/.incoming-'.$id.'-'.bin2hex(random_bytes(4)); if (!mkdir($tmp,0770,false)) return $this->render('归档暂存失败，可重试',503);
            $ok=copy($src,$tmp.'/'.$meta['attachment']);
            if (!$ok || hash_file('sha256',$tmp.'/'.$meta['attachment'])!==$meta['sha256'] || file_put_contents($tmp.'/MANIFEST.json',$payload,LOCK_EX)===false) {
                @unlink($tmp.'/'.$meta['attachment']); @unlink($tmp.'/MANIFEST.json'); @rmdir($tmp);
                return $this->render('归档复制或清单失败，可重试',503);
            }
            if (!@rename($tmp,$dest)) { @unlink($tmp.'/'.$meta['attachment']); @unlink($tmp.'/MANIFEST.json'); @rmdir($tmp); return $this->render('归档接收失败，可重试',503); }
            $meta['state']='QUEUED_FOR_WATCHER'; $meta['archived_by']=$this->uid(); $meta['delivered_at']=gmdate('c'); $meta['batch_dir']=$id; $this->writePaper($meta);
            return $this->render('已交付归档队列，尚未完成最终归档',200);
        } finally { flock($lf,LOCK_UN); fclose($lf); }
    }
    #[NoAdminRequired]
    #[NoCSRFRequired]
    public function file(string $id): Response {
        $uid=$this->uid(); if (!$uid) return new JSONResponse(['error'=>'forbidden'],403);
        $meta=$this->readPaper($id); if (!$meta) return new JSONResponse(['error'=>'forbidden'],403);
        $isOwner=(($meta['owner_id']??'')===$uid); $isAdmin=false;
        if (class_exists('OCA\\LabPapers\\Identity\\Directory')) { try { $d=\OC::$server->query('OCA\\LabPapers\\Identity\\Directory'); $pr=$d->profile($uid); $isAdmin=!empty($pr['admin'])&&!empty($pr['active']); } catch(\Throwable){} }
        if (!$isOwner && !$isAdmin) return new JSONResponse(['error'=>'forbidden'],403);
        $path=$this->root().'/files/'.$id.'/'.$meta['attachment'];
        if (!is_file($path)) return new JSONResponse(['error'=>'not found'],404);
        return new DataDownloadResponse((string)file_get_contents($path),$meta['attachment'],'application/octet-stream');
    }
}
