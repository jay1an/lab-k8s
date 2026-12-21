"""Measure the existing R44 acceptance workspace without touching student builds."""
from pathlib import Path
from urllib.parse import unquote
import sys,json,datetime

sys.path.insert(0,str(Path(__file__).resolve().parent))
import exchange_workspace as w
import exchange_rollout as r
from exchange_release import require,k,get

vol='pvc-2dd00556-d7ea-4d6c-9c13-6a855dc8a886'
if __name__=='__main__':
    require(sys.argv[1:] in (['--measure'],['--rapid']),'mode')
    require(k('config','current-context')=='kubernetes-admin@lab-gpu-cloud','cluster')
    require(get('pv',vol)['spec']['claimRef']['namespace']==w.ns,'owner changed')
    w.version=json.loads(r.marker(r.cpu).read_text())
    with w.login(w.a) as s:
        last=w.read(s)
        require(last['status']=='stopped' and not w.pods(),'pilot not stopped')
        if last['template_version_id']!=w.version['id']:
            sys.path.insert(0,str(Path(__file__).resolve().parent/'r54'))
            import online
            active=w.api(s,'/api/v2/templates/'+r.old[r.cpu]['template_id'])['active_version_id']
            require(active==last['template_version_id']==online.version(r.cpu),'template changed')
            w.version={'id':active}
        s.headers['X-CSRF-Token']=unquote(next(c.value for c in s.cookies if c.name=='csrf_token'))
        if sys.argv[1]=='--rapid':
            w.trial(s,normal_start=True,persistent=True,rapid_restart=True)
        w.trial(s,normal_start=True,persistent=True)
        count=4 if sys.argv[1]=='--rapid' else 2
        for build in reversed(w.api(s,w.route+'/builds?limit='+str(count))[1::2]):
            print('Build',build['created_at'])
            require(build['transition']=='start','start missing')
            stamp=lambda x:datetime.datetime.fromisoformat(x.replace('Z','+00:00')).timestamp()
            times=w.api(s,'/api/v2/workspacebuilds/'+build['id']+'/timings')
            for key,rows in times.items():
                for row in rows or []:
                    if key!='provisioner_timings' or row['resource'].startswith(('coder_stage','data.external.lab_policy','kubernetes_deployment')):
                        print(row['stage'],row.get('resource','')[:40],*[round(stamp(row[a])-stamp(build['created_at']),3) for a in ('started_at','ended_at')])
