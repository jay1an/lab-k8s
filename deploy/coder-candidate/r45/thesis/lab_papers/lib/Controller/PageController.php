<?php
declare(strict_types=1);
namespace OCA\LabPapers\Controller;

use OC\Security\CSRF\CsrfTokenManager;
use OCP\AppFramework\Controller;
use OCP\AppFramework\Http;
use OCP\AppFramework\Http\DataDownloadResponse;
use OCP\AppFramework\Http\JSONResponse;
use OCP\AppFramework\Http\Response;
use OCP\AppFramework\Http\TemplateResponse;
use OCP\AppFramework\Http\Attribute\NoAdminRequired;
use OCP\AppFramework\Http\Attribute\NoCSRFRequired;
use OCP\IConfig;
use OCP\IRequest;
use OCP\IURLGenerator;
use OCP\IUserSession;
use OCP\IGroupManager;

class PageController extends Controller {
    public function __construct(string $appName, IRequest $request, private IUserSession $users,
        private IGroupManager $groups, private IConfig $config, private IURLGenerator $url,
        private CsrfTokenManager $csrf) { parent::__construct($appName, $request); }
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
        usort($out, fn($a,$b)=>strcmp((string)($b['created_at']??''),(string)($a['created_at']??'')));
        return $out;
    }
    private function render(string $msg='', int $status=200): TemplateResponse {
        $uid=$this->uid(); $teacher=$this->teacher(); $student=$this->student(); $papers=[];
        if ($teacher || $student) {
            foreach ($this->papers() as $p) {
                if ($teacher || ($uid && ($p['owner_id']??'')===$uid)) {
                    $p['file_url']=$this->url->linkToRoute('lab_papers.page.file',['id'=>$p['id']]);
                    $p['confirm_url']=$this->url->linkToRoute('lab_papers.page.confirm',['id'=>$p['id']]);
                    $papers[]=$p;
                }
            }
        }
        $params=['papers'=>$papers,'teacher'=>$teacher,'student'=>$student,
            'requesttoken'=>$this->csrf->getToken()->getEncryptedValue(),'msg'=>$msg,
            'url_submit'=>$this->url->linkToRoute('lab_papers.page.submit')];
        return new TemplateResponse('lab_papers','index',$params,'user',$status);
    }
    #[NoAdminRequired]
    #[NoCSRFRequired]
    public function index(): TemplateResponse {
        if (!$this->student() && !$this->teacher()) return $this->render('当前账号没有论文归档权限',403);
        return $this->render();
    }
    #[NoAdminRequired]
    public function submit(string $title='', string $category='', string $body='', string $publication='', string $doi=''): TemplateResponse {
        $uid=$this->uid();
        if (!$uid || !$this->student()) return $this->render('只有学生组可以提交论文',403);
        if (trim($title)==='' || !in_array($category,['thesis','journal','conference','other'],true)) return $this->render('标题和类别必填',400);
        $c=$this->request->getUploadedFile('attachment');
        if (!$c || ($c['error']??UPLOAD_ERR_NO_FILE)!==UPLOAD_ERR_OK) return $this->render('请选择附件',400);
        $name=basename((string)$c['name']);
        if ($name==='' || $name==='MANIFEST.json') return $this->render('MANIFEST.json 是保留名，请改名',409);
        $id=bin2hex(random_bytes(12)); $files=$this->root().'/files/'.$id; @mkdir($files,0770,true);
        $dst=$files.'/'.$name;
        if (!move_uploaded_file((string)$c['tmp_name'],$dst)) return $this->render('附件保存失败',500);
        $meta=['id'=>$id,'owner_id'=>$uid,'title'=>trim($title),'category'=>$category,'body'=>trim($body),
            'publication'=>trim($publication),'doi'=>trim($doi),'attachment'=>$name,'sha256'=>hash_file('sha256',$dst),
            'bytes'=>filesize($dst),'created_at'=>gmdate('c'),'state'=>'PENDING'];
        $this->writePaper($meta);
        return $this->render('提交成功，等待教师确认',200);
    }
    #[NoAdminRequired]
    public function confirm(string $id): TemplateResponse {
        if (!$this->teacher()) return $this->render('只有教师组可以确认归档',403);
        $lock=$this->root().'/locks/'.$id.'.lock'; @mkdir(dirname($lock),0770,true);
        $lf=fopen($lock,'c'); if (!$lf || !flock($lf,LOCK_EX)) return $this->render('归档锁定失败，可重试',503);
        try {
            $meta=$this->readPaper($id); if (!$meta) return $this->render('论文不存在',404);
            if (($meta['state']??'PENDING')==='QUEUED_FOR_WATCHER') return $this->render('该论文已交付 watcher 队列，重复确认不重复入队',200);
            $src=$this->root().'/files/'.$id.'/'.$meta['attachment'];
            if (!is_file($src) || hash_file('sha256',$src)!==$meta['sha256']) return $this->render('附件摘要不一致，未归档',409);
            $receive=getenv('LAB_PAPERS_RECEIVE') ?: ($this->root().'/archive-receive');
            $dest=$receive.'/'.$id;
            $manifest=['submission_id'=>$id,'owner_id'=>$meta['owner_id'],'title'=>$meta['title'],'category'=>$meta['category'],
                'body'=>$meta['body']??'','publication'=>$meta['publication']??'','doi'=>$meta['doi']??'',
                'files'=>[['name'=>$meta['attachment'],'sha256'=>$meta['sha256']]],'archived_by'=>$this->uid(),
                'state'=>'QUEUED_FOR_WATCHER','immutable_submission'=>false];
            $payload=json_encode($manifest,JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES);
            if (is_dir($dest)) {
                $old=json_decode((string)@file_get_contents($dest.'/MANIFEST.json'),true);
                if (!is_array($old) || ($old['files']??null)!==$manifest['files']) return $this->render('已存在不同归档批次，保留原件',409);
                $meta['state']='QUEUED_FOR_WATCHER'; $meta['delivered_at']=gmdate('c'); $meta['batch_dir']=$id; $this->writePaper($meta);
                return $this->render('该论文已交付 watcher 队列，重复确认不重复入队',200);
            }
            @mkdir($receive,0770,true); $stage=dirname($receive).'/.lab-papers-staging'; @mkdir($stage,0770,true);
            $tmp=$stage.'/.incoming-'.$id.'-'.bin2hex(random_bytes(4)); if (!mkdir($tmp,0770,false)) return $this->render('归档暂存失败，可重试',503);
            $ok=copy($src,$tmp.'/'.$meta['attachment']);
            if (!$ok || hash_file('sha256',$tmp.'/'.$meta['attachment'])!==$meta['sha256'] || file_put_contents($tmp.'/MANIFEST.json',$payload,LOCK_EX)===false) {
                @unlink($tmp.'/'.$meta['attachment']); @unlink($tmp.'/MANIFEST.json'); @rmdir($tmp);
                return $this->render('归档复制或清单失败，可重试',503);
            }
            if (!@rename($tmp,$dest)) { @unlink($tmp.'/'.$meta['attachment']); @unlink($tmp.'/MANIFEST.json'); @rmdir($tmp); return $this->render('归档接收失败，可重试',503); }
            $meta['state']='QUEUED_FOR_WATCHER'; $meta['delivered_at']=gmdate('c'); $meta['batch_dir']=$id; $this->writePaper($meta);
            return $this->render('已交付 watcher 队列，尚未完成最终归档',200);
        } finally { flock($lf,LOCK_UN); fclose($lf); }
    }
    #[NoAdminRequired]
    #[NoCSRFRequired]
    public function file(string $id): Response {
        $uid=$this->uid();
        if (!$uid || (!$this->student() && !$this->teacher())) return new JSONResponse(['error'=>'forbidden'],403);
        $meta=$this->readPaper($id);
        if (!$meta || (!$this->teacher() && ($meta['owner_id']??'')!==$uid)) return new JSONResponse(['error'=>'forbidden'],403);
        $path=$this->root().'/files/'.$id.'/'.$meta['attachment'];
        if (!is_file($path)) return new JSONResponse(['error'=>'not found'],404);
        return new DataDownloadResponse((string)file_get_contents($path),$meta['attachment'],'application/octet-stream');
    }
}
