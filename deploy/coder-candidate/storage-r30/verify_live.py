#!/usr/bin/env python3
"""Read two real observer cycles and compare member/admin views; no lifecycle or quota actions."""
import argparse
import datetime
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'deploy/coder-candidate/home-pilot-r22/operator'))
from common import BASE, BUNDLE, Browser, browser_for, old_admin, private_write


def stamp(text):
    return datetime.datetime.fromisoformat(text.replace('Z','+00:00')).timestamp()


def validate(home,target):
    if (home['coder_user_id']!=target['owner_id'] or home['status']!='READY'
            or home['backend']['volume_name']!=target['volume']
            or home['quota']['hard_limit_bytes']!=target['hard_limit_bytes']):
        raise ValueError('a reviewed Home binding/status/capacity changed')
    location=home.get('storage_location') or {}
    if location.get('status')!='fresh' or location.get('kind')!=target['backend_kind'] or not location.get('nodes'):
        return None
    times=[stamp(location['observed_at'])]
    if target['backend_kind']=='nfs':
        q=home['quota']
        if q.get('usage_status')!='fresh' or q.get('usage_source')!='project_quota' or type(q.get('used_bytes')) is not int:
            return None
        times.append(stamp(q['usage_observed_at']))
    return times


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bundle',type=Path,required=True)
    p.add_argument('--timeout',type=int,default=180)
    args=p.parse_args()
    bundle=args.bundle.resolve(strict=True)
    targets=json.loads((bundle/'private/homes.json').read_text())['homes']
    end=time.monotonic()+args.timeout
    public=Browser()
    public.api('GET','/api/v2/lab/platform/me',expected=(401,))
    _,_,raw=public.request('GET',BASE+'/lab/build-metadata.json')
    meta=json.loads(raw)
    if (meta['source_ref']!=(bundle/'SOURCE_REF').read_text().strip() or meta['environment']!='production'
            or meta['fixture_allowed'] is not False or meta['dirty'] is not False):
        raise ValueError('the reviewed production Portal is not live')
    with browser_for(old_admin(),admin=True) as admin:
        def read():
            return {t['owner_id']:admin.api('GET','/api/v2/lab/platform/admin/users/'+t['owner_id'])['home'] for t in targets}
        first=None
        while time.monotonic()<end:
            current=read()
            measured={t['owner_id']:validate(current[t['owner_id']],t) for t in targets}
            if all(measured.values()):
                if first is None:
                    first={'homes':current,'times':measured}
                    private_write(bundle/'evidence/observer-first-cycle.json',first)
                    print(json.dumps({'first_fresh_cycle':True,'owners':len(targets)}),flush=True)
                elif all(all(now-old>=30 for old,now in zip(first['times'][owner],times)) for owner,times in measured.items()):
                    private_write(bundle/'evidence/observer-second-cycle.json',{'homes':current,'times':measured})
                    break
            time.sleep(5)
        else:
            raise TimeoutError('two advancing fresh observer cycles were not confirmed; retain all data')
        accounts=json.loads((BUNDLE/'private/accounts.json').read_text())['accounts']
        comparisons=[]
        for account in [old_admin(),*[a for a in accounts if a['username'] in ('r22a','r22b')]]:
            is_admin=account['username']==old_admin()['username']
            with browser_for(account,admin=is_admin) as member:
                owner=member.me['subject']['coder_user_id']
                target=next(t for t in targets if t['owner_id']==owner)
                for _ in range(3):
                    own=member.api('GET','/api/v2/lab/platform/me/home')
                    managed=admin.api('GET','/api/v2/lab/platform/admin/users/'+owner)['home']
                    if own['storage_location']==managed['storage_location']:
                        break
                else:
                    raise ValueError('member/admin location views did not converge')
                if validate(own,target) is None:
                    raise ValueError('member storage observation is not fresh')
                if target['backend_kind']=='nfs':
                    for key in ('used_bytes','usage_status','usage_observed_at','usage_source'):
                        if own['quota'].get(key)!=managed['quota'].get(key):
                            raise ValueError('member/admin quota observations disagree')
                if not is_admin:
                    member.api('GET','/api/v2/lab/platform/admin/users/'+owner,expected=(403,))
                comparisons.append({'username':account['username'],'coder_user_id':owner,'same_admin_view':True,
                    'capacity_bytes':own['quota']['hard_limit_bytes'],'storage_location':own['storage_location'],
                    'quota':{k:own['quota'].get(k) for k in ('used_bytes','usage_status','usage_observed_at','usage_source')}})
    units=[]
    for unit in ('lab-storage-observer-nfs.service','lab-storage-observer-longhorn.service'):
        p=subprocess.run(['systemctl','show',unit,'-p','ActiveState','-p','SubState','-p','Result'],capture_output=True,text=True,timeout=5)
        state=dict(line.split('=',1) for line in p.stdout.splitlines() if '=' in line)
        if state.get('ActiveState')!='active' or state.get('SubState')!='running':
            raise ValueError('an observer service is not running')
        units.append({'unit':unit,**state})
    result={'two_advancing_cycles':True,'owners':comparisons,'services':units,'source_ref':meta['source_ref'],
            'production':True,'fixture_allowed':False,'workspace_actions':False,'quota_changes':False}
    private_write(bundle/'evidence/observer-live-verified.json',result)
    print(json.dumps({'verified':True,'two_advancing_cycles':True,'owners':len(comparisons),'services':len(units)}),flush=True)


if __name__=='__main__':
    main()
