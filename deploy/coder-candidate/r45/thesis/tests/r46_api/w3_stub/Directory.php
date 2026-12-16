<?php
declare(strict_types=1);
namespace OCA\LabPapers\Identity;
class Directory {
    public function profile(string $uid): array {
        $people=[
            'student1'=>['uid'=>'student1','name'=>'学生一','login'=>'student1','named'=>true,'student'=>true,'teacher'=>false,'admin'=>false,'active'=>true],
            'student2'=>['uid'=>'student2','name'=>'学生二','login'=>'student2','named'=>true,'student'=>true,'teacher'=>false,'admin'=>false,'active'=>true],
            'admin'=>['uid'=>'admin','name'=>'归档管理员','login'=>'admin','named'=>true,'student'=>false,'teacher'=>true,'admin'=>true,'active'=>true],
            'advisor1'=>['uid'=>'advisor1','name'=>'导师一','login'=>'advisor1','named'=>true,'student'=>false,'teacher'=>true,'admin'=>false,'active'=>true],
            'advisor2'=>['uid'=>'advisor2','name'=>'导师二','login'=>'advisor2','named'=>true,'student'=>false,'teacher'=>true,'admin'=>false,'active'=>true],
        ];
        return $people[$uid]??['uid'=>$uid,'name'=>'','login'=>$uid,'named'=>false,'student'=>false,'teacher'=>false,'admin'=>false,'active'=>false];
    }
    public function advisors(string $studentUid): array {
        return [['uid'=>'advisor1','name'=>'导师一','login'=>'advisor1'],['uid'=>'advisor2','name'=>'导师二','login'=>'advisor2']];
    }
    public function canReview(string $actorUid,string $ownerUid,string $advisorUid): bool { return $actorUid===$advisorUid; }
    public function assign(string $adminUid,string $studentUid,array $advisorUids,string $reason): void { /* W3 test double: no durable relation store */ }
    public function canAssignAdvisor(string $adminUid,string $studentUid,string $advisorUid): bool { return $adminUid==='admin' && in_array($advisorUid,['advisor1','advisor2'],true); }
    public function directory(): array { return [$this->profile('student1'),$this->profile('student2'),$this->profile('advisor1'),$this->profile('advisor2'),$this->profile('admin')]; }
}
