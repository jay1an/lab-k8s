import hashlib, json, os, re, shutil, subprocess, sys
from pathlib import Path
import requests
central=Path('/home/jay1an/coder/development')
sys.path.insert(0,str(central/'deploy/platform/nextcloud/library'))
from integration_test import Case

def main():
 c=Case(str(central/'target/review-r45.Q8MXYK2w'))
 try:
  c.setup(); app=c.instance/'nextcloud/apps/lab_papers'
  shutil.copytree('deploy/coder-candidate/r45/thesis/lab_papers',app)
  for rel in ['lib/Identity/Directory.php','lib/Identity/IdentityException.php']:
   data=subprocess.check_output(['git','-C',str(central),'show','977de1d5:deploy/coder-candidate/r45/thesis/lab_papers/'+rel],text=True)
   (app/rel).parent.mkdir(parents=True,exist_ok=True); (app/rel).write_text(data)
  tpl=subprocess.check_output(['git','-C',str(central),'show','9d7df1c1:deploy/coder-candidate/r45/thesis/lab_papers/templates/workspace.php'],text=True)
  (app/'templates/workspace.php').write_text(tpl)
  for rel in ['js/r46/workspace.js','css/r46/workspace.css']:
   data=subprocess.check_output(['git','-C',str(central),'show','9d7df1c1:deploy/coder-candidate/r45/thesis/lab_papers/'+rel],text=True)
   (app/rel).parent.mkdir(parents=True,exist_ok=True); (app/rel).write_text(data)
  c.occ('app:enable','lab_papers'); c.occ('app:disable','firstrunwizard')
  users={'s1':'学生一','s2':'学生二','t1':'导师一','t2':'导师二','adm':'档案管理员'}
  for g in ('lab-teachers','lab-library-admins'): c.occ('group:add',g)
  for u,name in users.items():
   env=dict(os.environ,OC_PASS='R46-Temp-'+u+'-9x')
   subprocess.run([str(c.instance/'php'),str(c.instance/'nextcloud/occ'),'user:add','--password-from-env','--display-name',name,u],cwd=c.instance,env=env,check=True,stdout=subprocess.DEVNULL)
   grp='lab-students' if u.startswith('s') else ('lab-library-admins' if u=='adm' else 'lab-teachers')
   if u=='adm': c.occ('group:adduser','lab-teachers',u)
   c.occ('group:adduser',grp,u)
  c.occ('config:system:set','allow_user_to_change_display_name','--value=false','--type=boolean')
  for k,v in [('student_group','lab-students'),('teacher_group','lab-teachers'),('admin_group','lab-library-admins'),('provider_id','1'),('v2_root',c.root/'v2'),('v2_queue_root',c.root/'q'),('v2_receipt_root',c.root/'r'),('v2_enabled','1')]: c.occ('config:app:set','lab_papers',k,'--value='+str(v))
  def login(u,pw):
   s=requests.Session(); s.trust_env=False; s.headers['Origin']=c.base; r=s.get(c.base+'/login',timeout=15); tok=re.search('data-requesttoken="([^"]+)"',r.text)[1]
   s.post(c.base+'/login',data={'user':u,'password':pw,'requesttoken':tok},headers={'requesttoken':tok},timeout=20); return s
  s1=login('s1','R46-Temp-s1-9x'); t1=login('t1','R46-Temp-t1-9x'); t2=login('t2','R46-Temp-t2-9x'); adm=login('adm','R46-Temp-adm-9x')
  base=c.base+'/index.php/apps/lab_papers'; api=base+'/api/v2'
  def token(s):
   r=s.get(base+'/',timeout=15); m=re.search(r'data-request-token="([^"]+)"',r.text); assert m,(r.status_code,r.text[-400:]); return m.group(1)
  def post(s,path,data):
   h={'requesttoken':token(s)}; return s.post(api+path,data=dict(data,requesttoken=h['requesttoken']),headers=h,timeout=20)
  r=post(adm,'/assign',{'studentUid':'s1','advisorUids[]':['t1'],'reason':'绑定'}); assert r.status_code==200,r.text
  r=post(s1,'/papers',{'title':'权限测试','authors[]':'学生一','advisor':'t1','missingReasons[]':['数据：理论研究未采集数据','代码：纯理论推导']}); assert r.status_code==201,r.text; pid=r.json()['data']['id']
  assert s1.get(api+f'/papers/{pid}',timeout=15).status_code==200
  assert t1.get(api+f'/papers/{pid}',timeout=15).status_code==403
  content=b'x'; sha=hashlib.sha256(content).hexdigest()
  r=post(s1,f'/papers/{pid}/files/init',{'path':'01-论文材料/a.pdf','size':1,'sha256':sha}); up=r.json()['data']['uploadId']
  rr=s1.post(api+f'/papers/{pid}/files/chunk?uploadId={up}&offset=0',data=content,headers={'requesttoken':token(s1)},timeout=20); assert rr.status_code==200,rr.text
  r=post(s1,f'/papers/{pid}/files/complete',{'uploadId':up}); assert r.status_code==200,r.text
  rev=s1.get(api+f'/papers/{pid}',timeout=15).json()['data']['revision']; r=post(s1,f'/papers/{pid}/submit',{'revision':rev}); assert r.status_code==200,r.text
  assert t1.get(api+f'/papers/{pid}',timeout=15).status_code==200
  rev=adm.get(api+f'/papers/{pid}',timeout=15).json()['data']['revision']
  r=post(adm,f'/papers/{pid}/reassign',{'revision':rev,'advisorUid':'t2','reason':'未绑定'}); assert r.status_code==409,r.text
  r=post(adm,'/assign',{'studentUid':'s1','advisorUids[]':['t1','t2'],'reason':'新增候选'}); assert r.status_code==200,r.text
  r=post(adm,f'/papers/{pid}/reassign',{'revision':rev,'advisorUid':'t2','reason':'改派'}); assert r.status_code==200 and r.json()['data']['advisor']['uid']=='t2',r.text
  assert t1.get(api+f'/papers/{pid}',timeout=15).status_code==403
  assert t2.get(api+f'/papers/{pid}',timeout=15).status_code==200
  c.occ('group:removeuser','lab-teachers','t2'); assert t2.get(api+f'/papers/{pid}',timeout=15).status_code==403
  c.occ('group:removeuser','lab-students','s1'); r=s1.get(api+'/papers',params={'scope':'mine'},timeout=15); assert r.status_code==200 and not r.json()['data']['items'],r.text
  rev=adm.get(api+f'/papers/{pid}',timeout=15).json()['data']['revision']; r=post(s1,f'/papers/{pid}/withdraw',{'revision':rev}); assert r.status_code==403,r.text
  c.occ('group:adduser','lab-students','s1')
  r=adm.get(api+'/directory',timeout=15); assert r.status_code==200 and r.json()['data']['total']>=4,r.text
  print('R46 W3 real Directory + W4 template compatibility PASS')
 finally: c.cleanup()
if __name__=='__main__': main()
