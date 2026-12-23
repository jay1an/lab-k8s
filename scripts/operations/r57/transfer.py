"""Migrate the verified pilot's two complete, unchanged rows. Never generate or override status."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import release
from release import review as r, p, tpl, require, k

query="""SELECT json_build_object('image',row_to_json(p),'job',row_to_json(j))
  FROM personal_images p JOIN personal_image_jobs j ON j.image_id=p.id"""


def source(admin):
    require(r.queue(admin)==('prepare','completed'),'preparation not complete')
    raw=subprocess.check_output([p.pg/'postgresql/16/bin/psql','-XAt','-v','ON_ERROR_STOP=1','-h',p.state,
        '-U','labpolicy','-d','postgres','-c',query],env={'LD_LIBRARY_PATH':str(p.pg/'x86_64-linux-gnu')})
    row=json.loads(raw)
    img,job=row['image'],row['job']
    r.validate(img,tpl.owner)
    require(img['status']=='ready' and img['approved_by']==admin and img['approved_at']
            and img['approved_digest']==p.pin and img['offset_bytes']==img['size_bytes']
            and img['image_ref']==tpl.pinned.REF and img['environment']=='pi-'+r.IMAGE.replace('-','')
            and not img['published_at'] and not img['revoked_at'] and img['reference']=='','pilot data drift')
    require(job['image_id']==img['id'] and job['action']=='prepare' and job['status']=='completed'
            and job['pool']==img['pool'] and job['digest']==img['digest'] and job['nodes']==list(tpl.pinned.TARGETS)
            and not job['lease_owner'] and not job['lease_id'] and not job['lease_until'],'job receipt mismatch')
    hashes=[]
    total=hashlib.sha256()
    with p.official.open('rb') as f:
        while block:=f.read(8<<20):
            total.update(block)
            hashes.append(hashlib.sha256(block).hexdigest())
    require(hashes==img['chunk_hashes'] and total.hexdigest()=='44897f3e63736d97c4fb0c1fc8f0ab69d6f063e2ca32c4c31cf9e982dc0b7574','bad upload hashes')
    print('PASS original archive and',len(hashes),'chunks, job, review and owner')
    return raw


def statement(raw,apply):
    # SQL sees hex only. No field is synthesized, recomputed or overwritten.
    # Refuse a changed or revoked record rather than resurrecting a prior copy.
    return """BEGIN;
SET LOCAL TIME ZONE 'UTC';
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='10s';
LOCK TABLE personal_images, personal_image_jobs IN SHARE ROW EXCLUSIVE MODE;
DO $transfer$
DECLARE
    src jsonb := convert_from(decode('%s','hex'),'UTF8')::jsonb;
    i personal_images;
    j personal_image_jobs;
BEGIN
    i := jsonb_populate_record(null::personal_images,src->'image');
    j := jsonb_populate_record(null::personal_image_jobs,src->'job');
    IF NOT EXISTS (SELECT 1 FROM subjects WHERE coder_user_id=i.owner_id AND status='active')
        OR EXISTS (SELECT 1 FROM platform_admins WHERE coder_user_id=i.owner_id)
        OR NOT EXISTS (SELECT 1 FROM platform_admins a JOIN subjects s USING(coder_user_id)
                         WHERE a.coder_user_id=i.approved_by AND s.status='active')
        OR (SELECT max(version) FROM schema_migrations)<>33 THEN
        RAISE EXCEPTION 'subject, reviewer or schema changed';
    END IF;
    IF NOT EXISTS(SELECT FROM personal_images) AND NOT EXISTS(SELECT FROM personal_image_jobs) THEN
        INSERT INTO personal_images SELECT (i).*;
        INSERT INTO personal_image_jobs SELECT (j).*;
    END IF;
    IF (SELECT count(*) FROM personal_images)<>1 OR (SELECT count(*) FROM personal_image_jobs)<>1
       OR NOT EXISTS (SELECT FROM personal_images p WHERE to_jsonb(p)=src->'image')
       OR NOT EXISTS (SELECT FROM personal_image_jobs q WHERE to_jsonb(q)=src->'job') THEN
        RAISE EXCEPTION 'copy verification mismatch';
    END IF;
END $transfer$;
SELECT 'exact-copy';
%s;"""%(raw.hex(),'COMMIT' if apply else 'ROLLBACK')


def nodes():
    for name in tpl.pinned.TARGETS:
        node=json.loads(k('get','node',name,'-o','json'))
        require(not node['spec'].get('unschedulable') and any(c['type']=='Ready' and c['status']=='True'
                for c in node['status']['conditions']),'node unavailable')
        pair={'lab.local/personal@'+tpl.pinned.INDEX,tpl.pinned.REF}
        require(sum(pair<=set(i['names']) for i in node['status']['images'])==1,'cache changed')
    print('PASS both T4 hosts Ready with the verified aliases')


def confirm():
    with p.w.login(p.w.a) as s:
        item,=p.identity.api(s,p.platform+'/personal-images')['items']
        require(item['id']==r.IMAGE and item['digest']==p.pin and item['status']=='ready'
            and item['visibility']=='private' and item['jupyter'] is True and item['allow_public'] is False,'live owner readback')
    print('PASS live Policy readback of one private CPU image for its owner')


def main(apply):
    require(release.current(release.app,release.app)['metadata']['annotations'].get(release.annotation)==tpl.policy_sha,
            'Policy release mismatch')
    release.verify()
    nodes()
    with p.single_runner(p.state,'verify'), r.verified() as (admin,*_):
        raw=source(admin)
        sql=tpl.t.trial_support.sql
        for commit in ([False,True] if apply else [False]):
            result=sql(statement(raw,commit)).strip().splitlines()
            require(result[-2:]==['exact-copy','COMMIT' if commit else 'ROLLBACK'],'copy verification')
            print('PASS two identical records',result[-1])
    if apply:
        confirm()


if __name__=='__main__':
    require(sys.argv[1:] in (['--check'],['--transfer']),'use --check or --transfer')
    main(sys.argv[1]=='--transfer')
