<?php
declare(strict_types=1);
namespace OCA\LabPapers\Controller;

use OCP\AppFramework\Controller;
use OCP\AppFramework\Http\DataDownloadResponse;
use OCP\AppFramework\Http\StreamResponse;
use OCP\AppFramework\Http\JSONResponse;
use OCP\AppFramework\Http\Response;
use OCP\AppFramework\Http\Attribute\NoAdminRequired;
use OCP\AppFramework\Http\Attribute\NoCSRFRequired;
use OCP\IConfig;
use OCP\IRequest;
use OCP\IUserSession;
use OCP\Files\IRootFolder;

class V2Controller extends Controller {
    private array $heldLocks=[];
    public function __construct(string $appName, IRequest $request, private IUserSession $users,
        private IConfig $config, private IRootFolder $rootFolder) { parent::__construct($appName,$request); }
    private function ok($data, int $status=200): JSONResponse { return new JSONResponse(['data'=>$data],$status); }
    private function fail(string $code,string $msg,int $status=400): JSONResponse { return new JSONResponse(['error'=>['code'=>$code,'message'=>$msg]],$status); }
    private function uid(): ?string { $u=$this->users->getUser(); return $u?->getUID(); }
    private function v2On(): bool { return in_array(strtolower((string)$this->config->getAppValue('lab_papers','v2_enabled','false')),['1','true','yes'],true); }
    private function directory(): ?object {
        if (!$this->v2On()) return null;
        $class='OCA\\LabPapers\\Identity\\Directory';
        if (!class_exists($class)) return null;
        try { return \OC::$server->query($class); } catch (\Throwable) { return null; }
    }
    private function profile(string $uid): ?array { $d=$this->directory(); if(!$d) return null; try { $p=$d->profile($uid); return is_array($p)?$p:null; } catch(\Throwable){ return null; } }
    private function root(): string {
        $r=trim((string)$this->config->getAppValue('lab_papers','v2_root',''));
        if ($r==='') $r=rtrim((string)$this->config->getSystemValue('datadirectory',''),'/').'/lab_papers/v2';
        return rtrim($r,'/');
    }
    private function queueRoot(): string {
        $r=trim((string)$this->config->getAppValue('lab_papers','v2_queue_root',''));
        if ($r==='') $r=$this->root().'/queue';
        return rtrim($r,'/');
    }
    private function receiptRoot(): string {
        $r=trim((string)$this->config->getAppValue('lab_papers','v2_receipt_root',''));
        if ($r==='') $r=trim((string)$this->config->getAppValue('lab_papers','receipt_root',''));
        return rtrim($r,'/');
    }
    private function papersDir(): string { return $this->root().'/papers'; }
    private function filesDir(string $id): string { return $this->root().'/files/'.$id; }
    private function load(string $id): ?array {
        if (!preg_match('/^[a-f0-9]{32}$/',$id)) return null;
        $x=json_decode((string)@file_get_contents($this->papersDir().'/'.$id.'.json'),true); return is_array($x)?$x:null;
    }
    private function savePaper(array $p): void {
        @mkdir($this->papersDir(),0770,true); $f=$this->papersDir().'/'.$p['id'].'.json'; $t=$f.'.tmp';
        if (file_put_contents($t,json_encode($p,JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES),LOCK_EX)===false || !rename($t,$f)) throw new \RuntimeException('paper metadata write failed');
    }
    private function all(): array {
        $out=[]; foreach (glob($this->papersDir().'/*.json') ?: [] as $f) { $x=json_decode((string)file_get_contents($f),true); if(is_array($x)) $out[]=$x; } return $out;
    }
    private function history(array &$p,string $action,string $reason=''): void {
        $p['history'][]=['at'=>gmdate('c'),'actor'=>$this->profile((string)$this->uid())??['uid'=>$this->uid()],'action'=>$action,'reason'=>$reason,'version'=>$p['version']??1,'revision'=>$p['revision']??1];
    }
    private function active(array $prof): bool { return !empty($prof['active']); }
    private function hasAccess(array $p,string $uid,array $prof): bool {
        if (!$this->active($prof)) return false;
        if (($p['owner']['uid']??'')===$uid) return !empty($prof['student']);
        if (!empty($prof['admin'])) return true;
        if (empty($prof['teacher']) || ($p['advisor']['uid']??'')!==$uid) return false;
        $d=$this->directory(); if(!$d) return false;
        try { if(!$d->canReview($uid,(string)($p['owner']['uid']??''),(string)($p['advisor']['uid']??''))) return false; } catch(\Throwable){ return false; }
        return in_array($this->effectiveState($p),['review','failed','queued','archived'],true);
    }
    private function reviewAccess(array $p,string $uid,array $prof): bool {
        if (!$this->active($prof) || ($p['owner']['uid']??'')===$uid) return false;
        if (!empty($prof['admin'])) return true;
        if (empty($prof['teacher'])) return false;
        if (($p['advisor']['uid']??'')!==$uid) return false;
        $d=$this->directory(); if(!$d) return false;
        try { return (bool)$d->canReview($uid,(string)($p['owner']['uid']??''),(string)($p['advisor']['uid']??'')); } catch(\Throwable){ return false; }
    }
    private function lockPaper(string $id): void {
        if (isset($this->heldLocks[$id])) return;
        $dir=$this->root().'/locks'; @mkdir($dir,0770,true);
        $lf=@fopen($dir.'/'.$id.'.lock','c'); if(!$lf) throw new \RuntimeException('paper lock failed');
        if(!flock($lf,LOCK_EX)) throw new \RuntimeException('paper lock failed');
        $this->heldLocks[$id]=$lf;
    }
    private function removeTree(string $path): void {
        if (is_link($path)||is_file($path)) { @unlink($path); return; }
        if (!is_dir($path)) return;
        foreach (scandir($path)?:[] as $n) if($n!=='.'&&$n!=='..') $this->removeTree($path.'/'.$n);
        @rmdir($path);
    }
    private function failure(array $p): array {
        $root=trim((string)$this->config->getAppValue('lab_papers','v2_failure_root','')); if($root==='') $root=$this->root().'/failures';
        if($root===''||$root[0]!=='/'||is_link($root)) return ['status'=>'none'];
        $file=$root.'/'.$p['id'].'/v'.(int)$p['version'].'.json'; if(is_link($file)||!is_file($file)) return ['status'=>'none'];
        if(filesize($file)>65536) return ['status'=>'invalid']; $r=json_decode((string)file_get_contents($file),true);
        $sha=(string)($p['manifestSha256']??''); if($sha==='') return ['status'=>'invalid'];
        if(!is_array($r)||($r['schema']??null)!==2||($r['paperId']??null)!==$p['id']||(int)($r['version']??0)!==(int)$p['version']||!is_string($r['manifestSha256']??null)||$r['manifestSha256']!==$sha||!in_array(strtolower((string)($r['status']??'')),['failed','error'],true)) return ['status'=>'invalid'];
        if(isset($r['number'])&&($p['number']??null)!==null&&$r['number']!==$p['number']) return ['status'=>'invalid'];
        $at=$r['at']??($r['failedAt']??null); if(!is_string($at)||!preg_match('/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?(Z|[+-]\d{2}:\d{2})$/',$at)) return ['status'=>'invalid']; try{$dt=new \DateTimeImmutable($at);}catch(\Throwable){return ['status'=>'invalid'];}
        return ['status'=>'ok','reason'=>(string)($r['reason']??$r['message']??'归档失败'),'at'=>$at,'code'=>$r['code']??'archive_failed'];
    }
    private function effectiveState(array $p): string {
        $state=(string)($p['state']??'draft');
        if($state==='queued'){ if($this->receipt($p)['status']==='ok') return 'archived'; if($this->failure($p)['status']==='ok') return 'failed'; }
        return $state;
    }
    private function receipt(array $p): array {
        $root=$this->receiptRoot(); if($root==='' || $root[0]!=='/') return ['status'=>'none'];
        $file=$root.'/'.$p['id'].'/v'.(int)$p['version'].'.json';
        if (is_link($file) || !is_file($file)) return ['status'=>'none'];
        if (filesize($file)>65536) return ['status'=>'invalid'];
        $r=json_decode((string)file_get_contents($file),true);
        if (!is_array($r) || ($r['schema']??null)!==2 || ($r['status']??null)!=='archived' || ($r['paperId']??null)!==$p['id']
            || (int)($r['version']??0)!==(int)$p['version'] || ($r['number']??null)!==($p['number']??null)
            || !isset($r['manifestSha256']) || !is_string($r['manifestSha256'])) return ['status'=>'invalid'];
        $expected=(string)($p['manifestSha256']??'');
        if ($expected==='') { $mf=$this->queueRoot().'/'.$p['id'].'/v'.(int)$p['version'].'/manifest.json'; if (is_file($mf)) $expected=hash_file('sha256',$mf); }
        if ($expected==='' || !hash_equals($expected,(string)$r['manifestSha256']) || !is_string($r['archivedAt']??null) || !preg_match('/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.[0-9]{1,6})?(Z|[+-]\d{2}:\d{2})$/',$r['archivedAt'])) return ['status'=>'invalid'];
        try { $dt=new \DateTimeImmutable($r['archivedAt']); } catch(\Throwable){ return ['status'=>'invalid']; }
        if ($dt->getOffset()!==0) return ['status'=>'invalid'];
        $fc=(int)($p['manifestFileCount']??-1); $tb=(int)($p['manifestTotalBytes']??-1);
        if (($fc<0||$tb<0)) { $mf=$this->queueRoot().'/'.$p['id'].'/v'.(int)$p['version'].'/manifest.json'; if(is_file($mf)){ $m=json_decode((string)file_get_contents($mf),true); if(is_array($m)){ $fc=count($m['files']??[]); $tb=array_sum(array_map(fn($f)=>(int)($f['size']??0),$m['files']??[])); } } }
        if (($r['fileCount']??null)!==$fc || ($r['totalBytes']??null)!==$tb) return ['status'=>'invalid'];
        return ['status'=>'ok','archivedAt'=>$r['archivedAt'],'manifestSha256'=>$r['manifestSha256']];
    }
    private function publicationYear(array $p): ?int {
        if(($p['publicationStatus']??'')!=='published') return null; $d=$p['publishedAt']??null; if(!is_string($d)||!preg_match('/^\d{4}-\d{2}-\d{2}$/',$d)) return null; $dt=\DateTimeImmutable::createFromFormat('!Y-m-d',$d); if($dt===false||$dt->format('Y-m-d')!==$d) return null; return (int)$dt->format('Y');
    }
    private function dto(array $p,array $prof): array {
        $r=$this->receipt($p); $fail=$this->failure($p); $state=$this->effectiveState($p);
        $actions=[]; $uid=(string)$this->uid();
        if (($p['owner']['uid']??'')===$uid) {
            if (in_array($state,['draft','returned'],true)) $actions[]='save';
            if (in_array($state,['draft','returned'],true)) $actions[]='submit';
            if (in_array($state,['returned','archived'],true)) $actions[]='revise';
            if ($state==='review') $actions[]='withdraw';
        }
        if ($this->reviewAccess($p,$uid,$prof) && $state==='review') { $actions[]='return'; $actions[]='approve'; }
        if ($this->reviewAccess($p,$uid,$prof) && $state==='failed') { $actions[]='retry'; $actions[]='approve'; }
        if (!empty($prof['admin'])) { $actions[]='reassign'; }
        if ($state==='draft' && ($p['owner']['uid']??'')===$uid) $actions=['save','submit'];
        $out=['id'=>$p['id'],'revision'=>$p['revision'],'version'=>$p['version'],'number'=>$p['number']??null,'createdAt'=>$p['createdAt']??null,'updatedAt'=>$p['updatedAt']??null,
            'title'=>$p['title']??'','authors'=>$p['authors']??[],'owner'=>$p['owner'],'advisor'=>$p['advisor']??null,'year'=>$this->publicationYear($p),'archiveYear'=>$p['archiveYear']??null,
            'publicationStatus'=>$p['publicationStatus']??'planned','publishedAt'=>$p['publishedAt']??null,
            'venue'=>$p['venue']??'','doi'=>$p['doi']??'','project'=>$p['project']??'','notes'=>$p['notes']??'',
            'missingReasons'=>$p['missingReasons']??[],'notifications'=>$p['notifications']??[],'versions'=>$p['versions']??[],'state'=>$state,'files'=>$p['files']??[],
            'history'=>$p['history']??[],'actions'=>array_values(array_unique($actions)),
            'backupStatus'=>$p['backupStatus']??'unverified'];
        if ($r['status']==='ok') $out['archivedAt']=$r['archivedAt']??null;
        if ($r['status']==='invalid') $out['receiptStatus']='invalid';
        if ($fail['status']==='ok') { $out['archiveFailure']=['reason'=>$fail['reason'],'at'=>$fail['at']]; }
        return $out;
    }
    private function normalizeAuthors($a): array {
        if (is_array($a)) { $out=[]; foreach($a as $v){$t=trim((string)$v); if($t!=='')$out[]=$t;} return array_values($out); }
        $s=trim((string)$a); if($s==='') return [];
        $parts=preg_split('/\s*[,，;；]\s*/u',$s); $out=[]; foreach($parts?:[] as $v){$t=trim((string)$v); if($t!=='')$out[]=$t;} return $out;
    }
    private function advisorUidParam(array $params): string {
        $v=$params['advisorUid']??($params['advisor']??'');
        if (is_array($v)) $v=$v['uid']??'';
        return trim((string)$v);
    }
    private function templateDirs(): array {
        $out=[]; foreach(['01-论文材料','02-原始数据','03-处理后数据','04-实验代码','05-模型与参数','06-实验结果','07-投稿与录用材料','08-其他材料'] as $d) $out[]=['fileId'=>bin2hex(random_bytes(8)),'path'=>$d,'size'=>0,'sha256'=>'','isDir'=>true];
        return $out;
    }
    private function hasSpecificReason(array $reasons,string $kind): bool {
        $pat=$kind==='data'?'/^\s*(数据|科研数据|data)\s*[:：]\s*(.+)$/iu':'/^\s*(代码|实验代码|code)\s*[:：]\s*(.+)$/iu';
        foreach($reasons as $v){ $s=trim(is_array($v)?(string)($v['reason']??''):(string)$v); if(!preg_match($pat,$s,$m)) continue; $why=trim((string)$m[2]); if(mb_strlen($why)<2) continue; if(in_array(strtolower($why),['不适用','无','没有','none','n/a','na','不采集'],true)) continue; return true; }
        return false;
    }
    private function filterItems(array $items,array $params): array {
        $get=fn($k)=>trim((string)($params[$k]??''));
        $search=$get('search'); if($search==='')$search=$get('q'); $title=$get('title');
        foreach(['year','publishedYear','project','student','owner','advisor','advisorUid','status','workflow','publicationStatus','doi','number'] as $k) {
            $v=$get($k); if($v==='') continue;
            $items=array_values(array_filter($items,function($p)use($k,$v){
                if($k==='year'||$k==='publishedYear') return (string)($p['year']??'')===$v;
                if($k==='student'||$k==='owner') return ($p['owner']['uid']??'')===$v || ($p['owner']['name']??'')===$v;
                if($k==='advisor'||$k==='advisorUid') return ($p['advisor']['uid']??'')===$v || ($p['advisor']['name']??'')===$v;
                if($k==='status'||$k==='workflow') return ($p['state']??'')===$v;
                if($k==='publicationStatus') return ($p['publicationStatus']??'')===$v;
                if($k==='doi') return str_contains((string)($p['doi']??''),$v);
                if($k==='number') return str_contains((string)($p['number']??''),$v);
                if($k==='project') return str_contains((string)($p['project']??''),$v);
                return true;
            }));
        }
        if($search!==''||$title!==''){
            $items=array_values(array_filter($items,function($p)use($search,$title){
                $authors=is_array($p['authors']??null)?implode(' ',(array)$p['authors']):(string)($p['authors']??'');
                if($search!=='' && (str_contains((string)($p['title']??''),$search)||str_contains($authors,$search)||str_contains((string)($p['doi']??''),$search)||str_contains((string)($p['number']??''),$search))) return true;
                if($title!=='' && str_contains((string)($p['title']??''),$title)) return true;
                return false;
            }));
        }
        return array_values($items);
    }
    #[NoAdminRequired] #[NoCSRFRequired]
    public function me(): JSONResponse {
        if (!$this->uid()) return $this->fail('unauthenticated','请先登录',401);
        if (!$this->directory()) return $this->fail('v2_unavailable','论文工作流依赖未启用',503);
        $p=$this->profile((string)$this->uid()); if(!$p) return $this->fail('profile_unavailable','账号目录不可用',503);
        $advisors=[]; try { $advisors=$this->directory()->advisors((string)$this->uid()); } catch(\Throwable){}
        $active=!empty($p['active']); $cap=['create'=>$active&&!empty($p['student']),'review'=>$active&&(!empty($p['teacher'])||!empty($p['admin'])),'manage'=>$active&&!empty($p['admin']),'directory'=>$active&&!empty($p['admin']),'export'=>$active&&!empty($p['admin']),'student'=>!empty($p['student']),'teacher'=>!empty($p['teacher']),'admin'=>!empty($p['admin']),'active'=>$active];
        return $this->ok(['profile'=>$p,'advisors'=>$advisors,'capabilities'=>$cap]);
    }
    #[NoAdminRequired] #[NoCSRFRequired]
    public function papers(): JSONResponse {
        if (!$this->uid()) return $this->fail('unauthenticated','请先登录',401);
        if (!$this->directory()) return $this->fail('v2_unavailable','论文工作流依赖未启用',503);
        $prof=$this->profile((string)$this->uid()); if(!$prof) return $this->fail('profile_unavailable','账号目录不可用',503);
        $scope=(string)$this->request->getParam('scope','mine'); $items=[];
        foreach ($this->all() as $p) {
            if ($scope==='all') { if (empty($prof['admin'])) continue; }
            elseif ($scope==='review') { if (!$this->reviewAccess($p,(string)$this->uid(),$prof) || !in_array($this->effectiveState($p),['review','failed'],true)) continue; }
            else { if (($p['owner']['uid']??'')!==(string)$this->uid() || !$this->hasAccess($p,(string)$this->uid(),$prof)) continue; }
            $items[]=$this->dto($p,$prof);
        }
        $items=$this->filterItems($items,$this->request->getParams());
        usort($items,function($a,$b){ $c=strcmp((string)($b['updatedAt']??''),(string)($a['updatedAt']??'')); return $c!==0?$c:strcmp((string)$a['id'],(string)$b['id']); });
        $total=count($items); $limit=(int)$this->request->getParam('limit',100); if($limit<1||$limit>200)$limit=100;
        $offset=(int)$this->request->getParam('offset',0);
        $cursor=trim((string)$this->request->getParam('cursor','')); if($cursor!=='' && preg_match('/^[A-Za-z0-9_-]+$/',$cursor)){ $dec=base64_decode(strtr($cursor,'-_','+/').str_repeat('=',(4-strlen($cursor)%4)%4),true); if($dec!==false && ctype_digit($dec)) $offset=(int)$dec; }
        if($offset<0)$offset=0; $page=array_slice($items,$offset,$limit); $next=null; if($offset+count($page)<$total){ $raw=(string)($offset+count($page)); $next=rtrim(strtr(base64_encode($raw),'+/','-_'),'='); }
        return $this->ok(['items'=>$page,'total'=>$total,'nextCursor'=>$next]);
    }
    #[NoAdminRequired] #[NoCSRFRequired]
    public function detail(string $id): JSONResponse {
        if (!$this->uid()) return $this->fail('unauthenticated','请先登录',401);
        if (!$this->directory()) return $this->fail('v2_unavailable','论文工作流依赖未启用',503);
        $prof=$this->profile((string)$this->uid()); $p=$this->load($id);
        if(!$prof) return $this->fail('profile_unavailable','账号目录不可用',503); if(!$p) return $this->fail('not_found','论文不存在',404);
        if(!$this->hasAccess($p,(string)$this->uid(),$prof)) return $this->fail('forbidden','无权访问',403);
        return $this->ok($this->dto($p,$prof));
    }
    #[NoAdminRequired]
    public function createPaper(): JSONResponse {
        if (!$this->uid()) return $this->fail('unauthenticated','请先登录',401);
        if (!$this->directory()) return $this->fail('v2_unavailable','论文工作流依赖未启用',503);
        $prof=$this->profile((string)$this->uid()); if(!$prof||empty($prof['student'])) return $this->fail('forbidden','只有学生可以创建论文',403);
        $params=$this->request->getParams(); $title=trim((string)($params['title']??''));
        if($title==='') return $this->fail('validation_failed','标题必填',400);
        $id=bin2hex(random_bytes(16)); $now=gmdate('c');
        $advisor=null; $auid=$this->advisorUidParam($params);
        if($auid!=='') { $ap=$this->profile($auid); $allowed=[]; try { foreach($this->directory()->advisors((string)$this->uid()) as $a) $allowed[]=(string)($a['uid']??''); } catch(\Throwable){} if(!$ap||empty($ap['teacher'])||!in_array($auid,$allowed,true)) return $this->fail('advisor_required','请选择已绑定的导师',400); $advisor=$ap; }
        $year=(int)($params['year']??date('Y'));
        $authors=$this->normalizeAuthors($params['authors']??($params['authors[]']??[]));
        $p=['id'=>$id,'revision'=>1,'version'=>1,'number'=>null,'year'=>$year,'title'=>$title,'authors'=>$authors,
            'owner'=>$prof,'advisor'=>$advisor,'publicationStatus'=>(string)($params['publicationStatus']??'planned'),
            'publishedAt'=>$params['publishedAt']??null,'venue'=>(string)($params['venue']??''),'doi'=>(string)($params['doi']??''),
            'project'=>(string)($params['project']??''),'notes'=>(string)($params['notes']??''),'missingReasons'=>is_array($params['missingReasons']??null)?array_values($params['missingReasons']):[],'state'=>'draft',
            'files'=>$this->templateDirs(),'history'=>[],'createdAt'=>$now,'updatedAt'=>$now,'backupStatus'=>'unverified'];
        $this->history($p,'create'); $this->savePaper($p);
        return $this->ok($this->dto($p,$prof),201);
    }
    private function ownerEdit(string $id,array $prof): array|JSONResponse { if(!$prof) return $this->fail('profile_unavailable','账号目录不可用',503); $this->lockPaper($id); $p=$this->load($id); if(!$p) return $this->fail('not_found','论文不存在',404); if(($p['owner']['uid']??'')!==(string)$this->uid()||empty($prof['student'])||empty($prof['active'])) return $this->fail('forbidden','只有本人可以编辑',403); return [$p,$prof]; }
    private function checkRevision(array $p): bool { $r=(int)$this->request->getParam('revision',0); return $r===(int)($p['revision']??0); }
    #[NoAdminRequired]
    public function save(string $id): JSONResponse {
        $x=$this->ownerEdit($id,$this->profile((string)$this->uid())); if($x instanceof JSONResponse) return $x; [$p,$prof]=$x;
        if(!$this->checkRevision($p)) return $this->fail('conflict','版本已变化，请刷新',409);
        if(!in_array($p['state']??'draft',['draft','returned'],true)) return $this->fail('state_conflict','当前状态不可编辑',409);
        $params=$this->request->getParams();
        foreach (['title','publicationStatus','publishedAt','venue','doi','project','notes','missingReasons','year'] as $k) if(array_key_exists($k,$params)) $p[$k]=$params[$k];
        if(array_key_exists('authors',$params)||array_key_exists('authors[]',$params)) $p['authors']=$this->normalizeAuthors($params['authors']??($params['authors[]']??[]));
        $auid=$this->advisorUidParam($params); if($auid!=='') { $ap=$this->profile($auid); $allowed=[]; try { foreach($this->directory()->advisors((string)$this->uid()) as $a) $allowed[]=(string)($a['uid']??''); } catch(\Throwable){} if(!$ap||empty($ap['teacher'])||!in_array($auid,$allowed,true)) return $this->fail('advisor_required','请选择已绑定的导师',400); $p['advisor']=$ap; }
        $p['revision']=(int)$p['revision']+1; $p['updatedAt']=gmdate('c'); $this->history($p,'save'); $this->savePaper($p);
        return $this->ok($this->dto($p,$prof));
    }
    #[NoAdminRequired]
    public function withdraw(string $id): JSONResponse {
        $uid=$this->uid(); if(!$uid) return $this->fail('unauthenticated','请先登录',401);
        if(!$this->directory()) return $this->fail('v2_unavailable','论文工作流依赖未启用',503);
        $prof=$this->profile($uid); if(!$prof||empty($prof['active'])||empty($prof['student'])) return $this->fail('forbidden','只有当前有效学生本人可以撤回',403);
        $this->lockPaper($id); $p=$this->load($id); if(!$p) return $this->fail('not_found','论文不存在',404);
        if(($p['owner']['uid']??'')!==$uid) return $this->fail('forbidden','只有论文本人可以撤回',403);
        if(!$this->checkRevision($p)) return $this->fail('conflict','版本已变化，请刷新',409);
        if($this->effectiveState($p)!=='review') return $this->fail('state_conflict','只有待审核论文可以撤回',409);
        $p['state']='draft'; $p['revision']=(int)$p['revision']+1; $p['updatedAt']=gmdate('c'); $this->history($p,'withdraw'); $this->savePaper($p);
        return $this->ok($this->dto($p,$prof));
    }
    #[NoAdminRequired]
    public function submit(string $id): JSONResponse {
        $x=$this->ownerEdit($id,$this->profile((string)$this->uid())); if($x instanceof JSONResponse) return $x; [$p,$prof]=$x;
        if(!$this->checkRevision($p)) return $this->fail('conflict','版本已变化，请刷新',409);
        if(!in_array($p['state']??'draft',['draft','returned'],true)) return $this->fail('state_conflict','当前状态不可提交',409);
        $ownerNow=$this->profile((string)($p['owner']['uid']??'')); $advisorNow=$this->profile((string)($p['advisor']['uid']??''));
        if(!$ownerNow||empty($ownerNow['active'])||empty($ownerNow['student'])||empty($ownerNow['named'])) return $this->fail('names_required','提交人当前身份或姓名不完整',400);
        if(!$advisorNow||empty($advisorNow['active'])||empty($advisorNow['teacher'])||empty($advisorNow['named'])) return $this->fail('advisor_required','导师当前身份或姓名不完整',400);
        $allowed=[]; try { foreach($this->directory()->advisors((string)$this->uid()) as $a) $allowed[]=(string)($a['uid']??''); } catch(\Throwable){}
        if(($p['advisor']['uid']??'')!==$advisorNow['uid'] || !in_array((string)$advisorNow['uid'],$allowed,true)) return $this->fail('advisor_required','导师绑定已失效',400);
        $p['owner']=$ownerNow; $p['advisor']=$advisorNow;
        if(trim((string)($p['title']??''))==='' || empty($p['authors'])) return $this->fail('validation_failed','标题和作者必填',400);
        if(($p['publicationStatus']??'')==='published') { $dt=isset($p['publishedAt'])?\DateTimeImmutable::createFromFormat('Y-m-d',(string)$p['publishedAt']):false; if($dt===false||$dt->format('Y-m-d')!==(string)$p['publishedAt']) return $this->fail('published_at_required','已发表论文必须填写有效发表日期',400); }
        $hasMaterial=false; $hasData=false; $hasCode=false; foreach($p['files']??[] as $f) if(!($f['isDir']??false)) { $path=(string)($f['path']??''); if(str_starts_with($path,'01-论文材料'))$hasMaterial=true; if(str_starts_with($path,'02-原始数据'))$hasData=true; if(str_starts_with($path,'04-实验代码'))$hasCode=true; }
        if(!$hasMaterial) return $this->fail('material_required','至少需要一份论文材料',400);
        $mr=is_array($p['missingReasons']??null)?$p['missingReasons']:[];
        if(!$hasData && !$this->hasSpecificReason($mr,'data')) return $this->fail('missing_reasons_required','缺少科研数据须说明原因',400);
        if(!$hasCode && !$this->hasSpecificReason($mr,'code')) return $this->fail('missing_reasons_required','缺少实验代码须说明原因',400);
        foreach(glob($this->root().'/uploads/*.json')?:[] as $uf){ $u=json_decode((string)@file_get_contents($uf),true); if(is_array($u)&&($u['paperId']??'')===$id&&(int)($u['version']??0)===(int)$p['version']) return $this->fail('upload_incomplete','仍有未完成或校验失败的上传',409); }
        $p['revision']=(int)$p['revision']+1; $p['state']='review'; $p['updatedAt']=gmdate('c'); $this->history($p,'submit'); $this->savePaper($p);
        return $this->ok($this->dto($p,$prof));
    }
    private function reviewerAction(string $id,string $action): JSONResponse {
        $prof=$this->profile((string)$this->uid()); if(!$prof) return $this->fail('profile_unavailable','账号目录不可用',503);
        $this->lockPaper($id);
        $p=$this->load($id); if(!$p) return $this->fail('not_found','论文不存在',404);
        if(!$this->checkRevision($p)) return $this->fail('conflict','版本已变化，请刷新',409);
        if(!$this->reviewAccess($p,(string)$this->uid(),$prof)||($p['owner']['uid']??'')===(string)$this->uid()) return $this->fail('forbidden','无权审核该论文',403);
        $eff=$this->effectiveState($p);
        if($action==='approve' && $eff==='archived') return $this->ok($this->dto($p,$prof));
        if($action==='approve' && $eff==='queued') return $this->ok($this->dto($p,$prof));
        if($eff==='failed') { if($action==='approve') { $this->lockPaper($id); $p=$this->load($id); $p['archiveRetryAt']=gmdate('c'); $p['updatedAt']=gmdate('c'); $this->history($p,'retry'); $this->savePaper($p); return $this->ok($this->dto($p,$prof)); } return $this->fail('state_conflict','归档失败，当前不可退回',409); }
        if(!in_array($eff, ['review','failed'], true)) return $this->fail('state_conflict','当前状态不可审核',409);
        if($action==='return') {
            $reason=trim((string)$this->request->getParam('reason','')); if($reason==='') return $this->fail('reason_required','退回必须填写意见',400);
            $p['state']='returned'; $p['revision']=(int)$p['revision']+1; $p['updatedAt']=gmdate('c'); $p['notifications'][]=['at'=>gmdate('c'),'to'=>(string)($p['owner']['uid']??''),'type'=>'returned','message'=>$reason,'paperId'=>$p['id'],'version'=>$p['version']]; $this->history($p,'return',$reason); $this->savePaper($p);
            return $this->ok($this->dto($p,$prof));
        }
        return $this->approvePaper($p,$prof);
    }
    #[NoAdminRequired] public function returnPaper(string $id): JSONResponse { return $this->reviewerAction($id,'return'); }
    #[NoAdminRequired] public function approve(string $id): JSONResponse { return $this->reviewerAction($id,'approve'); }
    private function approvePaper(array $p,array $prof): JSONResponse {
        // Verify the reviewer still sees the same revision and frozen files.
        $p['number']=$p['number']??null;
        $year=(int)(new \DateTimeImmutable('now',new \DateTimeZone('Asia/Singapore')))->format('Y');
        $seqFile=$this->root().'/sequences/'.$year.'.json'; @mkdir(dirname($seqFile),0770,true);
        $lf=fopen($this->root().'/sequences/.lock','c'); if(!$lf||!flock($lf,LOCK_EX)) return $this->fail('queue_failed','编号分配失败，请重试',503);
        try {
            if(empty($p['number'])) {
                $seq=(int)(json_decode((string)@file_get_contents($seqFile),true)['next']??1);
                $p['number']=sprintf('LAB-%d-%04d',$year,$seq); if(($p['archiveYear']??null)===null) $p['archiveYear']=$year;
                if(file_put_contents($seqFile,json_encode(['next'=>$seq+1]),LOCK_EX)===false) return $this->fail('queue_failed','编号保存失败，请重试',503);
            } else { $year=(int)($p['archiveYear']??$year); }
            $manifest=['schema'=>2,'paperId'=>$p['id'],'version'=>(int)$p['version'],'number'=>$p['number'],'archiveYear'=>$year,
                'owner'=>$p['owner'],'advisor'=>$p['advisor'],'approvedBy'=>$prof,'approvedAt'=>gmdate('c'),
                'metadata'=>['title'=>$p['title']??'','authors'=>$p['authors']??[],'publicationStatus'=>$p['publicationStatus']??'planned',
                    'publishedAt'=>$p['publishedAt']??null,'venue'=>$p['venue']??'','doi'=>$p['doi']??'','project'=>$p['project']??'','notes'=>$p['notes']??'','missingReasons'=>$p['missingReasons']??[]],
                'files'=>[]];
            $queue=$this->queueRoot().'/'.$p['id'].'/v'.$p['version']; @mkdir(dirname($queue),0770,true);
            $tmp=$this->queueRoot().'/.incoming-'.$p['id'].'-v'.$p['version'].'-'.bin2hex(random_bytes(4)); @mkdir($tmp.'/files',0770,true);
            foreach($p['files']??[] as $f) {
                if($f['isDir']??false) continue;
                $rel=(string)$f['path']; if($rel===''||str_contains($rel,'..')||str_starts_with($rel,'/')) { $this->removeTree($tmp); return $this->fail('file_invalid','文件路径无效',409); }
                $src=$this->filesDir($p['id']).'/'.$f['fileId'];
                if(!is_file($src)||hash_file('sha256',$src)!==($f['sha256']??'')) { $this->removeTree($tmp); return $this->fail('file_changed','文件在审核期间发生变化，请重新提交',409); }
                $dst=$tmp.'/files/'.$rel; @mkdir(dirname($dst),0770,true); if(!copy($src,$dst)) { $this->removeTree($tmp); return $this->fail('queue_failed','归档暂存失败，请重试',503); }
                $manifest['files'][]=['path'=>$rel,'size'=>(int)filesize($dst),'sha256'=>hash_file('sha256',$dst)];
            }
            if(empty($manifest['files'])) { $this->removeTree($tmp); return $this->fail('material_required','没有可归档文件',400); }
            $json=json_encode($manifest,JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES); if($json===false) { $this->removeTree($tmp); return $this->fail('queue_failed','清单生成失败',503); }
            if(file_put_contents($tmp.'/manifest.json',$json,LOCK_EX)===false) { $this->removeTree($tmp); return $this->fail('queue_failed','清单写入失败',503); }
            $hash=hash('sha256',$json); $p['manifestSha256']=$hash; $p['manifestFileCount']=count($manifest['files']); $p['manifestTotalBytes']=array_sum(array_map(fn($f)=>(int)($f['size']??0),$manifest['files'])); if(file_put_contents($tmp.'/READY',$hash."\n",LOCK_EX)===false) { $this->removeTree($tmp); return $this->fail('queue_failed','READY 写入失败',503); }
            if(is_dir($queue)) {
                $existing=@file_get_contents($queue.'/manifest.json');
                if($existing!==$json) { $this->removeTree($tmp); return $this->fail('queue_conflict','队列中已有不同批次，保留原件，请核对后重试',409); }
                $this->removeTree($tmp);
            } else { if(!@rename($tmp,$queue)) { $this->removeTree($tmp); return $this->fail('queue_failed','队列发布失败，请重试',503); } }
            $p['state']='queued'; $p['archiveRetryAt']=gmdate('c'); $p['revision']=(int)$p['revision']+1; $p['updatedAt']=gmdate('c'); $this->history($p,'approve'); $this->savePaper($p);
            return $this->ok($this->dto($p,$prof));
        } finally { flock($lf,LOCK_UN); fclose($lf); }
    }
    #[NoAdminRequired]
    public function revise(string $id): JSONResponse {
        $x=$this->ownerEdit($id,$this->profile((string)$this->uid())); if($x instanceof JSONResponse) return $x; [$p,$prof]=$x;
        if(!$this->checkRevision($p)) return $this->fail('conflict','版本已变化，请刷新',409);
        $stateNow=$this->effectiveState($p); $isArchived=($stateNow==='archived'); if(!($stateNow==='returned'||$isArchived)) return $this->fail('state_conflict','只有退回或已归档论文可修订',409);
        $old=$p['version']; $p['versions'][]=['version'=>$old,'number'=>$p['number']??null,'archiveYear'=>$p['archiveYear']??null,'state'=>$stateNow,'revisedAt'=>gmdate('c'),'files'=>$p['files']??[]]; @mkdir($this->root().'/versions/'.$p['id'].'/v'.$old,0770,true);
        foreach($p['files']??[] as $f) if(!($f['isDir']??false)) { $src=$this->filesDir($p['id']).'/'.$f['fileId']; @mkdir(dirname($this->root().'/versions/'.$p['id'].'/v'.$old.'/'.$f['path']),0770,true); @copy($src,$this->root().'/versions/'.$p['id'].'/v'.$old.'/'.$f['path']); }
        file_put_contents($this->root().'/versions/'.$p['id'].'/v'.$old.'/snapshot.json',json_encode($p,JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES));
        $p['version']=(int)$p['version']+1; $p['revision']=(int)$p['revision']+1; $p['state']='draft'; $p['updatedAt']=gmdate('c'); $this->history($p,'revise'); $this->savePaper($p);
        return $this->ok($this->dto($p,$prof));
    }
    #[NoAdminRequired]
    public function reassign(string $id): JSONResponse {
        $prof=$this->profile((string)$this->uid()); if(!$prof||empty($prof['admin'])||empty($prof['active'])) return $this->fail('forbidden','只有管理员可以改派',403);
        $this->lockPaper($id);
        $p=$this->load($id); if(!$p) return $this->fail('not_found','论文不存在',404);
        if(!$this->checkRevision($p)) return $this->fail('conflict','版本已变化，请刷新',409);
        if(in_array($this->effectiveState($p),['queued','archived'],true)) return $this->fail('state_conflict','已归档或其审核版本不可改派',409);
        $reason=trim((string)$this->request->getParam('reason','')); if($reason==='') return $this->fail('reason_required','改派必须填写原因',400);
        $auid=trim((string)$this->request->getParam('advisorUid','')); $advisor=$this->profile($auid);
        if(!$advisor||empty($advisor['teacher'])||empty($advisor['active'])||$auid===(string)$this->uid()) return $this->fail('advisor_required','请指定有效导师',400);
        $d=$this->directory(); if(!$d||!method_exists($d,'canAssignAdvisor')) return $this->fail('directory_unavailable','导师授权服务不可用',503);
        try { if(!$d->canAssignAdvisor((string)$this->uid(),(string)($p['owner']['uid']??''),$auid)) return $this->fail('advisor_unbound','该导师未绑定或已停用，请先维护师生关系',409); } catch(\Throwable){ return $this->fail('advisor_unbound','导师授权检查失败',409); }
        $p['advisor']=$advisor; $p['revision']=(int)$p['revision']+1; $p['updatedAt']=gmdate('c'); $this->history($p,'reassign',$reason); $this->savePaper($p);
        return $this->ok($this->dto($p,$prof));
    }
    // ---- files ----
    private function cleanPath(string $path): ?string { $path=trim($path,'/'); if($path===''||str_contains($path,'..')||str_starts_with($path,'/')||$path==='MANIFEST.json') return null; return $path; }
    #[NoAdminRequired] #[NoCSRFRequired]
    public function files(string $id): JSONResponse {
        if(!$this->uid()) return $this->fail('unauthenticated','请先登录',401); if(!$this->directory()) return $this->fail('v2_unavailable','论文工作流依赖未启用',503);
        $prof=$this->profile((string)$this->uid()); $p=$this->load($id); if(!$prof) return $this->fail('profile_unavailable','账号目录不可用',503); if(!$p) return $this->fail('not_found','论文不存在',404);
        if(!$this->hasAccess($p,(string)$this->uid(),$prof)) return $this->fail('forbidden','无权访问',403);
        return $this->ok(['items'=>$p['files']??[],'total'=>count($p['files']??[])]);
    }
    private function editablePaper(string $id): array|JSONResponse { $prof=$this->profile((string)$this->uid()); if(!$prof) return $this->fail('profile_unavailable','账号目录不可用',503); $this->lockPaper($id); $p=$this->load($id); if(!$p) return $this->fail('not_found','论文不存在',404); if(($p['owner']['uid']??'')!==(string)$this->uid()||empty($prof['active'])||empty($prof['student'])||!in_array($p['state']??'', ['draft','returned'],true)) return $this->fail('forbidden','当前状态不可编辑文件',403); return [$p,$prof]; }
    #[NoAdminRequired]
    public function mkdirFile(string $id): JSONResponse {
        $x=$this->editablePaper($id); if($x instanceof JSONResponse) return $x; [$p,$prof]=$x; $path=$this->cleanPath((string)$this->request->getParam('path','')); if(!$path) return $this->fail('validation_failed','目录路径无效',400);
        foreach($p['files']??[] as $f) if(($f['path']??'')===$path) return $this->fail('exists','目录已存在',409);
        $p['files'][]=['fileId'=>bin2hex(random_bytes(8)),'path'=>$path,'size'=>0,'sha256'=>'','isDir'=>true]; $p['revision']=(int)$p['revision']+1; $p['updatedAt']=gmdate('c'); $this->history($p,'mkdir'); $this->savePaper($p);
        return $this->ok(['path'=>$path,'isDir'=>true]);
    }
    #[NoAdminRequired]
    public function renameFile(string $id): JSONResponse {
        $x=$this->editablePaper($id); if($x instanceof JSONResponse) return $x; [$p,$prof]=$x; $fid=(string)$this->request->getParam('fileId',''); $path=$this->cleanPath((string)$this->request->getParam('path','')); if(!$path) return $this->fail('validation_failed','新路径无效',400);
        $ok=false; foreach($p['files'] as &$f) if(($f['fileId']??'')===$fid) { foreach($p['files'] as $g) if(($g['path']??'')===$path && ($g['fileId']??'')!==$fid) { unset($f); return $this->fail('exists','目标路径已存在',409); } $f['path']=$path; $ok=true; break; } unset($f);
        if(!$ok) return $this->fail('not_found','文件不存在',404); $p['revision']=(int)$p['revision']+1; $p['updatedAt']=gmdate('c'); $this->history($p,'rename'); $this->savePaper($p); return $this->ok(['fileId'=>$fid,'path'=>$path]);
    }
    #[NoAdminRequired]
    public function deleteFile(string $id): JSONResponse {
        $x=$this->editablePaper($id); if($x instanceof JSONResponse) return $x; [$p,$prof]=$x; $fid=(string)$this->request->getParam('fileId',''); $found=false; $next=[];
        foreach($p['files']??[] as $f) if(($f['fileId']??'')===$fid){ $found=true; if(!($f['isDir']??false)) @unlink($this->filesDir($id).'/'.$f['fileId']); } else $next[]=$f;
        if(!$found) return $this->fail('not_found','文件不存在',404); $p['files']=$next; $p['revision']=(int)$p['revision']+1; $p['updatedAt']=gmdate('c'); $this->history($p,'delete'); $this->savePaper($p); return $this->ok(['deleted'=>$fid]);
    }
    #[NoAdminRequired]
    public function importFile(string $id): JSONResponse {
        $x=$this->editablePaper($id); if($x instanceof JSONResponse) return $x; [$p,$prof]=$x; $nodeId=(int)$this->request->getParam('nodeId',0); if($nodeId<=0) return $this->fail('node_required','请选择有权读取的 Nextcloud 文件',400);
        try { $folder=$this->rootFolder->getUserFolder((string)$this->uid()); $nodes=$folder->getById($nodeId); if(!$nodes) return $this->fail('forbidden','文件不可读',403); $node=$nodes[0]; if(!$node->isReadable()) return $this->fail('forbidden','文件不可读',403); $name=basename($node->getName()); $path=$this->cleanPath((string)$this->request->getParam('path',$name)); if(!$path) return $this->fail('validation_failed','目标路径无效',400);
            $tmp=$this->root().'/uploads/.import-'.bin2hex(random_bytes(6)); @mkdir($this->root().'/uploads',0770,true); $in=$node->fopen('rb'); $out=fopen($tmp,'wb'); if(!$in||!$out){ if(is_resource($in))fclose($in); if(is_resource($out))fclose($out); @unlink($tmp); return $this->fail('write_failed','文件导入失败',503); } stream_copy_to_stream($in,$out); fclose($in); fclose($out);
        } catch(\Throwable){ return $this->fail('forbidden','文件不可读',403); }
        return $this->storePath($p,$path,$tmp,'import');
    }
    #[NoAdminRequired]
    public function initUpload(string $id): JSONResponse {
        $x=$this->editablePaper($id); if($x instanceof JSONResponse) return $x; [$p,$prof]=$x; $path=$this->cleanPath((string)$this->request->getParam('path','')); if(!$path||strlen($path)>1024) return $this->fail('validation_failed','上传路径无效',400); $size=(int)$this->request->getParam('size',0); if($size<0) return $this->fail('validation_failed','大小无效',400); $sha=(string)$this->request->getParam('sha256','');
        $uploads=$this->root().'/uploads'; @mkdir($uploads,0770,true); $uploadId=null; $offset=0;
        foreach(glob($uploads.'/*.json')?:[] as $f){$u=json_decode((string)file_get_contents($f),true); if(is_array($u)&&($u['paperId']??'')===$id&&($u['owner']??'')===(string)$this->uid()&&(int)($u['version']??0)===(int)$p['version']&&($u['path']??'')===$path&&($u['size']??-1)===$size&&($u['sha256']??'')===$sha){$uploadId=$u['uploadId'];$offset=(int)($u['offset']??0);break;}}
        if($uploadId===null){$uploadId=bin2hex(random_bytes(16)); $u=['uploadId'=>$uploadId,'paperId'=>$id,'owner'=>(string)$this->uid(),'version'=>(int)$p['version'],'path'=>$path,'size'=>$size,'sha256'=>$sha,'offset'=>0]; file_put_contents($uploads.'/'.$uploadId.'.json',json_encode($u)); @mkdir($uploads.'/'.$uploadId,0770,true); $offset=0;}
        return $this->ok(['uploadId'=>$uploadId,'chunkSize'=>1048576,'offset'=>$offset]);
    }
    #[NoAdminRequired]
    public function chunk(string $id): JSONResponse {
        $x=$this->editablePaper($id); if($x instanceof JSONResponse) return $x; [$p,$prof]=$x; $uploadId=(string)$this->request->getParam('uploadId',''); $offset=(int)$this->request->getParam('offset',-1); if(!preg_match('/^[a-f0-9]{32}$/',$uploadId)||$offset<0) return $this->fail('validation_failed','分片参数无效',400);
        $f=$this->root().'/uploads/'.$uploadId.'.json'; $u=json_decode((string)@file_get_contents($f),true); if(!is_array($u)||($u['paperId']??'')!==$id||($u['owner']??'')!==(string)$this->uid()||(int)($u['version']??0)!==(int)$p['version']) return $this->fail('not_found','上传不存在',404);
        $cur=(int)$u['offset']; $part=$this->root().'/uploads/'.$uploadId.'/part-'.sprintf('%08d',$offset);
        if($offset<$cur){ if(!is_file($part)||$offset+filesize($part)>$cur) return $this->fail('conflict','分片偏移不一致',409); return $this->ok(['offset'=>$cur]); }
        if($offset!==$cur) return $this->fail('conflict','分片偏移不一致',409);
        $in=@fopen('php://input','rb'); $out=@fopen($part,'wb'); if(!$in||!$out){ if(is_resource($in))fclose($in); if(is_resource($out))fclose($out); return $this->fail('upload_failed','分片写入失败',503); } $written=stream_copy_to_stream($in,$out); fclose($in); fclose($out); if($written===false) return $this->fail('upload_failed','分片写入失败',503);
        if($cur+(int)$written>(int)$u['size']){ @unlink($part); return $this->fail('too_long','分片超出声明大小',409); }
        $u['offset']=$cur+(int)$written; file_put_contents($f,json_encode($u)); return $this->ok(['offset'=>$u['offset']]);
    }
    #[NoAdminRequired]
    public function complete(string $id): JSONResponse {
        $x=$this->editablePaper($id); if($x instanceof JSONResponse) return $x; [$p,$prof]=$x; $uploadId=(string)$this->request->getParam('uploadId',''); $f=$this->root().'/uploads/'.$uploadId.'.json'; $u=json_decode((string)@file_get_contents($f),true); if(!is_array($u)||($u['paperId']??'')!==$id||($u['owner']??'')!==(string)$this->uid()||(int)($u['version']??0)!==(int)$p['version']) return $this->fail('not_found','上传不存在',404); if((int)$u['offset']!==(int)$u['size']) return $this->fail('incomplete','上传尚未完成',409);
        $parts=[]; foreach(glob($this->root().'/uploads/'.$uploadId.'/part-*')?:[] as $part){ if(preg_match('/^part-(\d+)$/',basename($part),$m)) $parts[(int)$m[1]]=$part; } ksort($parts);
        $combined=$this->root().'/uploads/'.$uploadId.'/combined'; $out=fopen($combined,'wb'); if(!$out) return $this->fail('write_failed','文件写入失败',503); $pos=0;
        foreach($parts as $off=>$part){ if((int)$off!==$pos){ fclose($out); return $this->fail('chunk_gap','分片不连续或不完整',409); } $sz=filesize($part); if($pos+(int)$sz>(int)$u['size']){ fclose($out); return $this->fail('too_long','分片超出声明大小',409); } $in=fopen($part,'rb'); if(!$in){fclose($out);return $this->fail('write_failed','文件写入失败',503);} stream_copy_to_stream($in,$out); fclose($in); $pos+=(int)$sz; } fclose($out);
        if($pos!==(int)$u['size'] || filesize($combined)!==(int)$u['size'] || ($u['sha256']!=='' && hash_file('sha256',$combined)!==$u['sha256'])) return $this->fail('checksum_mismatch','上传摘要不一致',409);
        $res=$this->storePath($p,(string)$u['path'],$combined,'complete'); if($res instanceof JSONResponse && $res->getStatus()===200) { @unlink($f); $this->removeTree($this->root().'/uploads/'.$uploadId); } return $res;
    }
    private function storeFile(array $p,array $prof,string $path,string $content,string $action): JSONResponse {
        foreach($p['files']??[] as $f) if(($f['path']??'')===$path) return $this->fail('exists','文件已存在',409);
        $fid=bin2hex(random_bytes(8)); @mkdir($this->filesDir($p['id']),0770,true); $dst=$this->filesDir($p['id']).'/'.$fid; if(file_put_contents($dst,$content,LOCK_EX)===false) return $this->fail('write_failed','文件写入失败',503);
        $entry=['fileId'=>$fid,'path'=>$path,'size'=>strlen($content),'sha256'=>hash('sha256',$content),'isDir'=>false]; $p['files'][]=$entry; $p['revision']=(int)$p['revision']+1; $p['updatedAt']=gmdate('c'); $this->history($p,$action); $this->savePaper($p); return $this->ok($entry,200);
    }
    #[NoAdminRequired]
    public function cancelUpload(string $id): JSONResponse {
        $x=$this->editablePaper($id); if($x instanceof JSONResponse) return $x; [$p,$prof]=$x; $uploadId=(string)$this->request->getParam('uploadId',''); if(!preg_match('/^[a-f0-9]{32}$/',$uploadId)) return $this->fail('validation_failed','上传标识无效',400);
        $f=$this->root().'/uploads/'.$uploadId.'.json'; $u=json_decode((string)@file_get_contents($f),true); if(!is_array($u)||($u['paperId']??'')!==$id||($u['owner']??'')!==(string)$this->uid()||(int)($u['version']??0)!==(int)$p['version']) return $this->fail('not_found','上传不存在',404);
        @unlink($f); $this->removeTree($this->root().'/uploads/'.$uploadId); return $this->ok(['cancelled'=>$uploadId]);
    }
    private function storePath(array $p,string $path,string $tmp,string $action): JSONResponse {
        foreach($p['files']??[] as $f) if(($f['path']??'')===$path) { @unlink($tmp); return $this->fail('exists','文件已存在',409); }
        $fid=bin2hex(random_bytes(8)); @mkdir($this->filesDir($p['id']),0770,true); $dst=$this->filesDir($p['id']).'/'.$fid;
        if(!@rename($tmp,$dst)) { if(!copy($tmp,$dst)) { @unlink($tmp); return $this->fail('write_failed','文件写入失败',503); } @unlink($tmp); }
        $size=filesize($dst); $sha=hash_file('sha256',$dst); $entry=['fileId'=>$fid,'path'=>$path,'size'=>$size,'sha256'=>$sha,'isDir'=>false]; $p['files'][]=$entry; $p['revision']=(int)$p['revision']+1; $p['updatedAt']=gmdate('c'); $this->history($p,$action); $this->savePaper($p); return $this->ok($entry,200);
    }
    #[NoAdminRequired] #[NoCSRFRequired]
    public function download(string $id): Response {
        if(!$this->uid()) return $this->fail('unauthenticated','请先登录',401); if(!$this->directory()) return $this->fail('v2_unavailable','论文工作流依赖未启用',503);
        $prof=$this->profile((string)$this->uid()); $p=$this->load($id); if(!$prof) return $this->fail('profile_unavailable','账号目录不可用',503); if(!$p) return $this->fail('not_found','论文不存在',404);
        if(!$this->hasAccess($p,(string)$this->uid(),$prof)) return new JSONResponse(['error'=>['code'=>'forbidden','message'=>'无权访问']],403);
        $fid=(string)$this->request->getParam('fileId',''); foreach($p['files']??[] as $f) if(($f['fileId']??'')===$fid && !($f['isDir']??false)) { $path=$this->filesDir($id).'/'.$fid; if(!is_file($path)) return new JSONResponse(['error'=>['code'=>'not_found','message'=>'文件不存在']],404); return new StreamResponse($path,200,['Content-Type'=>'application/octet-stream','Content-Disposition'=>'attachment; filename*=UTF-8\'\''.rawurlencode(basename((string)$f['path']))]); }
        return new JSONResponse(['error'=>['code'=>'not_found','message'=>'文件不存在']],404);
    }
    // ---- admin/exports ----
    #[NoAdminRequired] #[NoCSRFRequired]
    public function directoryList(): JSONResponse {
        if(!$this->uid()) return $this->fail('unauthenticated','请先登录',401); if(!$this->directory()) return $this->fail('v2_unavailable','论文工作流依赖未启用',503);
        $prof=$this->profile((string)$this->uid()); if(!$prof||empty($prof['admin'])) return $this->fail('forbidden','只有管理员可以查看目录',403);
        $d=$this->directory(); $limit=(int)$this->request->getParam('limit',50); $cursor=(string)$this->request->getParam('cursor',''); $query=trim((string)$this->request->getParam('query',''));
        if(method_exists($d,'directoryPage')) { try { $res=$d->directoryPage((string)$this->uid(),$limit,$cursor,$query); return $this->ok($res); } catch(\Throwable){} }
        if(method_exists($d,'people')) { try { $res=$d->people((string)$this->uid(),$limit,$cursor,$query); if(is_array($res)&&isset($res['items'])) return $this->ok($res); if(is_array($res)) { $items=[]; foreach($res as $p){ if(is_array($p)&&isset($p['uid'])) { $prof=$this->profile((string)$p['uid'])??$p; $advs=[]; try{$advs=$d->advisors((string)$p['uid']);}catch(\Throwable){} $items[]=array_merge($prof,['advisors'=>$advs]); } } return $this->ok(['items'=>$items,'total'=>count($items),'nextCursor'=>null]); } } catch(\Throwable){} }
        $items=[]; foreach($this->all() as $p){ foreach([$p['owner']??null,$p['advisor']??null] as $pr){ if(is_array($pr)&&isset($pr['uid'])&&!isset($items[$pr['uid']])){ $advs=[]; try{$advs=$d->advisors((string)$pr['uid']);}catch(\Throwable){} $items[$pr['uid']]=array_merge($this->profile((string)$pr['uid'])??$pr,['advisors'=>$advs]); } } }
        $items=array_values(array_filter($items,fn($x)=>$query===''||stripos((string)($x['name']??''),$query)!==false||stripos((string)($x['login']??''),$query)!==false)); $total=count($items); return $this->ok(['items'=>array_slice($items,0,$limit),'total'=>$total,'nextCursor'=>$limit<$total?$limit:null]);
    }
    #[NoAdminRequired]
    public function assign(): JSONResponse {
        if(!$this->uid()) return $this->fail('unauthenticated','请先登录',401); if(!$this->directory()) return $this->fail('v2_unavailable','论文工作流依赖未启用',503);
        $prof=$this->profile((string)$this->uid()); if(!$prof||empty($prof['admin'])) return $this->fail('forbidden','只有管理员可以维护关系',403);
        $student=trim((string)$this->request->getParam('studentUid','')); $advisors=$this->request->getParam('advisorUids',[]); $reason=trim((string)$this->request->getParam('reason','')); if(!is_array($advisors)||$reason===''||$student==='') return $this->fail('validation_failed','参数不完整',400);
        try { $this->directory()->assign((string)$this->uid(),$student,$advisors,$reason); } catch(\Throwable){ return $this->fail('assign_failed','关系维护失败',503); }
        return $this->ok(['studentUid'=>$student,'advisorUids'=>$advisors]);
    }
    private function safeCell($v): string { $s=(string)$v; if($s!==''&&in_array($s[0],['=','+','-','@','\t','\r'],true)) return "'".$s; return $s; }
    private function xlsx(array $rows,array $columns): string {
        $letters=[]; $n=count($columns); for($i=0;$i<$n;$i++){ $x=$i+1; $col=''; while($x>0){$m=($x-1)%26;$col=chr(65+$m).$col;$x=intdiv($x-1,26);} $letters[]=$col; }
        $xml='<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>';
        $r=1; $xml.='<row r="1">'; foreach($columns as $i=>$c){$xml.='<c r="'.$letters[$i].'1" t="inlineStr"><is><t>'.htmlspecialchars($this->safeCell($c),ENT_XML1|ENT_QUOTES,'UTF-8').'</t></is></c>';} $xml.='</row>';
        foreach($rows as $row){ $r++; $xml.='<row r="'.$r.'">'; foreach($columns as $i=>$c){$v=$row[$c]??''; if(is_array($v))$v=implode('; ',$v); if(is_bool($v))$v=$v?'1':'0'; $xml.='<c r="'.$letters[$i].$r.'" t="inlineStr"><is><t>'.htmlspecialchars($this->safeCell($v),ENT_XML1|ENT_QUOTES,'UTF-8').'</t></is></c>';} $xml.='</row>'; }
        $xml.='</sheetData></worksheet>';
        $tmp=tempnam(sys_get_temp_dir(),'labxlsx'); $zip=new \ZipArchive(); if($zip->open($tmp,\ZipArchive::CREATE|\ZipArchive::OVERWRITE)!==true) throw new \RuntimeException('xlsx create failed');
        $zip->addFromString('[Content_Types].xml','<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>');
        $zip->addFromString('_rels/.rels','<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>');
        $zip->addFromString('xl/workbook.xml','<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="papers" sheetId="1" r:id="rId1"/></sheets></workbook>');
        $zip->addFromString('xl/_rels/workbook.xml.rels','<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>');
        $zip->addFromString('xl/worksheets/sheet1.xml',$xml); $zip->close(); $bytes=file_get_contents($tmp); @unlink($tmp); return $bytes===false?'':$bytes;
    }
    private function accessibleAll(string $uid,array $prof): array { $out=[]; foreach($this->all() as $p){ if($this->hasAccess($p,$uid,$prof)) $out[]=$this->dto($p,$prof); } return $out; }
    private function exportRows(string $type,array $items): array {
        if($type==='audit'){ $rows=[]; foreach($items as $p) foreach($p['history']??[] as $h) $rows[]=['paperId'=>$p['id'],'title'=>$p['title']??'','year'=>$p['year']??'','actor'=>is_array($h['actor']??null)?($h['actor']['name']??($h['actor']['uid']??'')):(string)($h['actor']??''),'action'=>$h['action']??'','reason'=>$h['reason']??'','at'=>$h['at']??'','version'=>$h['version']??'']; return [$rows,['paperId','title','year','actor','action','reason','at','version']]; }
        if($type==='files'){ $rows=[]; foreach($items as $p) foreach($p['files']??[] as $f) $rows[]=['paperId'=>$p['id'],'title'=>$p['title']??'','year'=>$p['year']??'','path'=>$f['path']??'','size'=>$f['size']??0,'sha256'=>$f['sha256']??'','isDir'=>($f['isDir']??false)?'1':'0']; return [$rows,['paperId','title','year','path','size','sha256','isDir']]; }
        $rows=[]; foreach($items as $p) $rows[]=['id'=>$p['id'],'number'=>$p['number']??'','title'=>$p['title']??'','year'=>$p['year']??'','owner'=>$p['owner']['name']??'','advisor'=>$p['advisor']['name']??'','status'=>$p['state']??'','publicationStatus'=>$p['publicationStatus']??'','doi'=>$p['doi']??'','version'=>$p['version']??'']; return [$rows,['id','number','title','year','owner','advisor','status','publicationStatus','doi','version']];
    }
    private function cleanupExports(): void {
        $dir=$this->root().'/exports'; $files=$this->root().'/export-files';
        foreach(glob($dir.'/*.json')?:[] as $f){$j=json_decode((string)@file_get_contents($f),true); if(is_array($j)&&strtotime((string)($j['createdAt']??''))<time()-7*86400){ @unlink($f); $id=basename($f,'.json'); @unlink($files.'/'.$id.'.xlsx'); @unlink($files.'/'.$id.'.zip'); @unlink($dir.'/'.$id.'.job.json'); @unlink($dir.'/'.$id.'.log'); }}
    }
    #[NoAdminRequired] #[NoCSRFRequired]
    public function export(): Response {
        if(!$this->uid()) return $this->fail('unauthenticated','请先登录',401); if(!$this->directory()) return $this->fail('v2_unavailable','论文工作流依赖未启用',503);
        $prof=$this->profile((string)$this->uid()); if(!$prof) return $this->fail('profile_unavailable','账号目录不可用',503);
        $params=$this->request->getParams(); $type=(string)($params['type']??'ledger'); $paperId=(string)($params['paperId']??'');
        if($paperId!=='') { $p=$this->load($paperId); if(!$p) return $this->fail('not_found','论文不存在',404); if(!$this->hasAccess($p,(string)$this->uid(),$prof)) return $this->fail('forbidden','无权导出',403);
            $verReq=(int)($params['version']??0); $hist=null; $baseFiles=[]; $metaOut=$this->dto($p,$prof);
            if($verReq>0 && $verReq!==(int)$p['version']) { $snap=$this->root().'/versions/'.$p['id'].'/v'.$verReq.'/snapshot.json'; if(!is_file($snap)) return $this->fail('not_found','历史版本不存在',404); $hist=json_decode((string)file_get_contents($snap),true); if(!is_array($hist)) return $this->fail('not_found','历史版本不可读',404); $metaOut=$hist; foreach($hist['files']??[] as $f) if(!($f['isDir']??false)) $baseFiles[]=[$this->root().'/versions/'.$p['id'].'/v'.$verReq.'/'.(string)$f['path'],(string)$f['path']]; }
            else { foreach($p['files']??[] as $f) if(!($f['isDir']??false)) { $src=$this->filesDir($p['id']).'/'.$f['fileId']; if(is_file($src)) $baseFiles[]=[$src,(string)$f['path']]; } }
            $tmp=tempnam(sys_get_temp_dir(),'labzip'); $zip=new \ZipArchive(); $zip->open($tmp,\ZipArchive::CREATE|\ZipArchive::OVERWRITE); $zip->addFromString('paper.json',json_encode($metaOut,JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES)); foreach($baseFiles as [$src,$name]) $zip->addFile($src,$name); $zip->close(); return new StreamResponse($tmp,200,['Content-Type'=>'application/zip','Content-Disposition'=>'attachment; filename="paper-'.$p['id'].'-v'.($verReq?:$p['version']).'.zip"','Content-Length'=>(string)filesize($tmp)]);
        }
        if(empty($prof['admin'])) return $this->fail('forbidden','只有管理员可以导出台账',403);
        $items=$this->filterItems($this->accessibleAll((string)$this->uid(),$prof),$params); [$rows,$cols]=$this->exportRows($type,$items); $bytes=$this->xlsx($rows,$cols); $tmp=tempnam(sys_get_temp_dir(),'labxlsx'); file_put_contents($tmp,$bytes);
        return new StreamResponse($tmp,200,['Content-Type'=>'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','Content-Disposition'=>'attachment; filename="lab-papers-'.$type.'.xlsx"','Content-Length'=>(string)strlen($bytes)]);
    }
    private function bundleItems(array $params,array $prof): array {
        $raw=$params['items']??null; $items=[];
        if(is_string($raw)){ $dec=json_decode($raw,true); if(is_array($dec)) $raw=$dec; }
        if(is_array($raw)){ foreach($raw as $it){ if(is_array($it)&&isset($it['paperId'],$it['version'])) $items[]=['paperId'=>(string)$it['paperId'],'version'=>(int)$it['version']]; } }
        if(!$items){ foreach($this->filterItems($this->accessibleAll((string)$this->uid(),$prof),$params) as $p){ if(($p['state']??'')==='archived') $items[]=['paperId'=>$p['id'],'version'=>(int)$p['version']]; } }
        return $items;
    }
    private function refreshExport(array $job): array {
        if(($job['state']??'')==='running' && !empty($job['output']) && is_file($job['output'])) { $job['state']='done'; $job['processed']=(int)($job['count']??0); $job['message']=''; }
        elseif(($job['state']??'')==='running' && !empty($job['pid'])) { $alive=@file_exists('/proc/'.$job['pid']); if(!$alive){ $job['state']='failed'; $job['message']=trim((string)@file_get_contents((string)($job['log']??''))) ?: '批量资料导出失败'; } }
        $job['status']=$job['state']??'failed'; return $job;
    }
    #[NoAdminRequired]
    public function createExport(): JSONResponse {
        if(!$this->uid()) return $this->fail('unauthenticated','请先登录',401); if(!$this->directory()) return $this->fail('v2_unavailable','论文工作流依赖未启用',503);
        $prof=$this->profile((string)$this->uid()); if(!$prof||empty($prof['admin'])||empty($prof['active'])) return $this->fail('forbidden','只有管理员可以批量导出',403);
        $this->cleanupExports(); $id=bin2hex(random_bytes(16)); $dir=$this->root().'/exports'; $files=$this->root().'/export-files'; @mkdir($dir,0770,true); @mkdir($files,0770,true);
        $type=(string)$this->request->getParam('type','ledger'); $params=$this->request->getParams();
        if($type==='bundle') {
            $items=$this->bundleItems($params,$prof); if(!$items) return $this->fail('items_required','没有可导出的已归档档案',400);
            $cmd=trim((string)$this->config->getAppValue('lab_papers','v2_bundle_command','')); if($cmd==='') return $this->fail('bundle_unavailable','批量资料导出作业未配置',503);
            $archive=trim((string)$this->config->getAppValue('lab_papers','v2_archive_root','')); $w1=trim((string)$this->config->getAppValue('lab_papers','v2_bundle_w1_source',''));
            $output=$files.'/'.$id.'.zip'; $jobFile=$dir.'/'.$id.'.job.json'; $log=$dir.'/'.$id.'.log';
            $payload=['items'=>$items,'archiveRoot'=>$archive,'output'=>$output,'w1Source'=>$w1,'jobId'=>$id];
            if(file_put_contents($jobFile,json_encode($payload,JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES))===false) return $this->fail('export_failed','导出作业写入失败',503);
            $full=$cmd.' '.escapeshellarg($jobFile).' >'.escapeshellarg($log).' 2>&1 & echo $!'; $out=[]; $rc=0; @exec($full,$out,$rc); $pid=trim((string)($out[0]??''));
            if($rc!==0||$pid==='') return $this->fail('export_failed','导出作业启动失败',503);
            $job=['id'=>$id,'type'=>'bundle','state'=>'running','status'=>'running','createdAt'=>gmdate('c'),'count'=>count($items),'processed'=>0,'processedItems'=>[],'downloadUrl'=>'/index.php/apps/lab_papers/api/v2/exports/'.$id.'/download','message'=>'','pid'=>$pid,'output'=>$output,'log'=>$log];
            file_put_contents($dir.'/'.$id.'.json',json_encode($job,JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES)); return $this->ok($job,202);
        }
        $items=$this->filterItems($this->accessibleAll((string)$this->uid(),$prof),$params); [$rows,$cols]=$this->exportRows($type,$items);
        try { $bytes=$this->xlsx($rows,$cols); if($bytes===''||file_put_contents($files.'/'.$id.'.xlsx',$bytes)===false) throw new \RuntimeException('write'); $job=['id'=>$id,'type'=>$type,'state'=>'done','status'=>'done','createdAt'=>gmdate('c'),'count'=>count($items),'processed'=>count($items),'downloadUrl'=>'/index.php/apps/lab_papers/api/v2/exports/'.$id.'/download','message'=>''];
        if(file_put_contents($dir.'/'.$id.'.json',json_encode($job,JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES))===false) throw new \RuntimeException('job'); }
        catch(\Throwable){ return $this->fail('export_failed','导出文件生成失败，请重试',503); }
        return $this->ok($job,202);
    }
    private function exportJob(string $id): ?array { if(!preg_match('/^[a-f0-9]{32}$/',$id)) return null; $j=json_decode((string)@file_get_contents($this->root().'/exports/'.$id.'.json'),true); return is_array($j)?$j:null; }
    #[NoAdminRequired] #[NoCSRFRequired]
    public function exportStatus(string $id): JSONResponse {
        if(!$this->uid()) return $this->fail('unauthenticated','请先登录',401); if(!$this->directory()) return $this->fail('v2_unavailable','论文工作流依赖未启用',503);
        $prof=$this->profile((string)$this->uid()); if(!$prof||empty($prof['admin'])) return $this->fail('forbidden','只有管理员可以查看导出',403);
        $this->cleanupExports(); $j=$this->exportJob($id); if(!$j) return $this->fail('not_found','导出不存在',404); $j=$this->refreshExport($j); file_put_contents($this->root().'/exports/'.$id.'.json',json_encode($j,JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES)); return $this->ok($j);
    }
    #[NoAdminRequired] #[NoCSRFRequired]
    public function exportDownload(string $id): Response {
        if(!$this->uid()) return $this->fail('unauthenticated','请先登录',401); if(!$this->directory()) return $this->fail('v2_unavailable','论文工作流依赖未启用',503);
        $prof=$this->profile((string)$this->uid()); if(!$prof||empty($prof['admin'])) return $this->fail('forbidden','只有管理员可以下载导出',403);
        $this->cleanupExports(); $j=$this->exportJob($id); if(!$j) return $this->fail('not_found','导出不存在',404); $j=$this->refreshExport($j); if(($j['state']??'')!=='done') return $this->fail('not_ready','导出尚未完成',409); $file=$this->root().'/export-files/'.$id.(($j['type']??'')==='bundle'?'.zip':'.xlsx'); if(!is_file($file)) return $this->fail('not_found','导出文件已过期或不存在',404); $ct=($j['type']??'')==='bundle'?'application/zip':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'; $name=$id.(($j['type']??'')==='bundle'?'.zip':'.xlsx');
        return new StreamResponse($file,200,['Content-Type'=>$ct,'Content-Disposition'=>'attachment; filename="lab-papers-export-'.$name.'"','Content-Length'=>(string)filesize($file)]);
    }
}
