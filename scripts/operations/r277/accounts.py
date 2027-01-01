"""One-time, additive onboarding of the five reviewed training accounts.

The original three are identified by the existing release binding. The extra
two are the verified platform administrator and the existing manual starter
enrollment. No account is selected on the basis of a display name or a group.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from uuid import UUID

OPS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(OPS))
import policy_summary
from release_bundle import context, k, require
from r71 import rollout_tools
from r71.service_state import both, step
import training_scope
from verification_accounts import release_profiles

ROOT = OPS.parents[1]
MIGRATION = 'services/lab-policy/migrations/0048_training_bindings.sql'
CANDIDATES = """
SELECT json_agg(json_build_object(
    'owner',s.coder_user_id, 'volume', h.volume_name, 'admin',a.coder_user_id IS NOT NULL,
    'profile',e.profile,'cards',b.gpu_standard))
FROM subjects s JOIN homes h USING(coder_user_id)
JOIN budgets b USING(coder_user_id)
JOIN namespace_status ns USING(coder_user_id)
LEFT JOIN platform_admins a USING(coder_user_id)
LEFT JOIN student_enrollments e ON e.owner_id=s.coder_user_id
WHERE s.status='active' AND h.initialized AND h.status='READY' AND ns.ready
  AND h.backend_kind='longhorn' AND h.storage_class='lab-home-longhorn'
  AND NOT EXISTS(SELECT FROM student_services p WHERE p.owner_id=s.coder_user_id)
  AND NOT EXISTS(SELECT FROM member_registrations r WHERE r.coder_user_id=s.coder_user_id);
"""


def cohort(rows, pilots, admin):
    result = {}
    for row in rows or []:
        owner = str(UUID(row['owner']))
        volume = 'lab-home-' + UUID(owner).hex + '-r34' if row['volume'].startswith('lab-home-') else 'pvc-' + str(UUID(row['volume'].removeprefix('pvc-')))
        require(row['volume'] == volume and owner not in result, 'changed personal volume or duplicate')
        if owner in pilots and not row['admin'] and not row['profile']:
            origin, mode = 'pilot', 'shared' if row['cards'] else 'approval'
        elif owner == admin and row['admin'] and not row['profile']:
            origin, mode = 'administrator', 'shared'
        elif row['profile'] == 'starter' and not row['admin'] and row['cards'] == 0:
            origin, mode = 'enrollment', 'single'
        else:
            raise ValueError('unreviewed training account')
        result[owner] = (volume, origin, mode)
    require(len(result)==5 and len(pilots)==3 and set(pilots) | {admin} <= result.keys()
            and sum(x[1]=='enrollment' for x in result.values())==1, 'training roster changed')
    return result


def verify_home(owner, volume):
    ns = training_scope.owner_namespace(owner)
    records = json.loads(k('get','pvc','-n',ns,'-o','json'))['items']
    home, = [p for p in records if p['spec'].get('storageClassName')=='lab-home-longhorn']
    meta, spec = home['metadata'], home['spec']
    require(meta['labels']['lab.example/owner-id']==owner and not meta.get('deletionTimestamp')
            and home['status']['phase']=='Bound' and volume==spec['volumeName']
            and spec['accessModes']==['ReadWriteMany'], 'personal claim changed')
    if volume=='pvc-'+meta['uid']:
        return ''
    require(volume=='lab-home-'+UUID(owner).hex+'-r34', 'unexpected static volume')
    pv = json.loads(k('get','pv',volume,'-o','json'))
    labels = pv['metadata']['labels']
    ref, csi = pv['spec']['claimRef'],pv['spec']['csi']
    require(not pv['metadata'].get('deletionTimestamp') and pv['status']['phase']=='Bound'
            and labels['lab.example/owner-id']==owner and labels['lab.example/r34-canonical']=='true'
            and pv['spec']['persistentVolumeReclaimPolicy']=='Retain'
            and pv['spec']['accessModes']==['ReadWriteMany'] and ref['uid']==meta['uid']
            and ref['namespace']==ns and ref['name']==meta['name']
            and csi['driver']=='driver.longhorn.io' and csi['volumeHandle'],'unexpected retained volume')
    return hashlib.sha256('|'.join((meta['uid'],pv['metadata']['uid'],csi['volumeHandle'])).encode()).hexdigest()


def apply_schema(source, members):
    # Use the same embedded, replayable SQL and transaction lock as Policy.
    sql = subprocess.check_output(['git','cat-file','blob',source+':'+MIGRATION],cwd=ROOT,text=True,timeout=10)
    require(sql == (ROOT/MIGRATION).read_text(), 'unexpected migration source')
    values = ','.join(f"('{o}'::uuid,'{v}','{origin}','{mode}','{pin}')" for o,(v,origin,mode,pin) in members.items())
    change = f"""
    BEGIN;
    SET LOCAL statement_timeout='10s';
    SELECT pg_advisory_xact_lock(721039471);
    DO $$ BEGIN
      IF (SELECT max(version) FROM schema_migrations) NOT IN (47,48)
         OR EXISTS(SELECT FROM training_jobs WHERE finished_at IS NULL) THEN
         RAISE EXCEPTION 'unexpected schema or active training';
      END IF;
    END $$;
    {sql}
    INSERT INTO schema_migrations(version) VALUES(48) ON CONFLICT DO NOTHING;
    CREATE TEMP TABLE rollout(owner_id uuid PRIMARY KEY,volume_name text,origin text,mode text,retained_pin text) ON COMMIT DROP;
    INSERT INTO rollout VALUES {values};
    SELECT count(*) FROM (SELECT s.coder_user_id FROM subjects s JOIN rollout r ON r.owner_id=s.coder_user_id
           ORDER BY s.coder_user_id FOR UPDATE OF s) locked;
    INSERT INTO training_bindings(owner_id,volume_name,origin,mode,retained_pin)
        SELECT * FROM rollout ON CONFLICT DO NOTHING;
    DO $$ BEGIN
      IF (SELECT count(*) FROM rollout r JOIN training_bindings t USING(owner_id,volume_name,origin,mode,retained_pin)
          JOIN account_training_permissions p USING(owner_id) WHERE t.revision=1) <> 5
         OR (SELECT count(*) FROM training_bindings) <> 5 THEN
        RAISE EXCEPTION 'rollout does not match approved accounts';
      END IF;
    END $$;
    COMMIT;
    """
    p = subprocess.run(['kubectl','--context',context,*policy_summary.EXEC,'-i',*policy_summary.PSQL],
                       input=change,text=True,capture_output=True,timeout=22)
    require(p.returncode==0,'binding transaction failed, check schema, registered cohort and active training')


def install(apply):
    require(k('config','current-context')==context, 'unexpected cluster')
    start=step(both())
    require(start in ('r274','r277a'), 'only prepare from a pre-migration release')
    svc=rollout_tools.services()
    accounts=release_profiles(svc.p.identity,svc.members)
    members=cohort(policy_summary.read(k,CANDIDATES),svc.members,accounts['admin']['coder_user_id'])
    members = {o:(*item,verify_home(o,item[0])) for o,item in members.items()}
    token=hashlib.sha256(json.dumps(members, sort_keys=True).encode()).hexdigest()
    print('Reviewed cohort fingerprint',token)
    for owner in members:
        training_scope.install(owner,True)
    print('PASS five personal volume identities, restricted namespaces and training role dry runs')
    if apply:
        from r71.versions import R277_API
        require(start=='r277a' and token==apply, 'review the installed Runtime and account set')
        for owner in members:
            training_scope.install(owner,False)
            training_scope.install(owner,False,verify=True)
        apply_schema(R277_API.source,members)
        print('PASS five verified receipts. Existing budgets, account roles and files untouched.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',metavar='REVIEWED_COHORT_SHA256')
    install(parser.parse_args().apply)
