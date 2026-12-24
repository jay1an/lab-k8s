"""Publish just the single-user catalog link without changing active Coder templates."""
import json
from pathlib import Path
import subprocess
import sys
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import release as first
from release import tpl, p, review, k, require, current, app, Release, deploy, catalog

revision='487c7c093cccb9e1ccb4b9bead61f3160ea77d1a'
digest='fdedb8509790989dd72f0ab150a849bc4914ee3e88b436800530290a3545d480'
version='d0067b25-5eeb-412c-ae81-6278f49f1830'


def verify(versions=None):
    expected=catalog.public_items(catalog.catalog(versions))
    require(len(expected)==3,'official image count changed')
    others=[a for a,_ in p.identity.cloud['accounts']() if a['username'] in ('r22a','r22b','r8-admin')]
    require(len(others)==3,'QA accounts')
    for a in [p.w.a]+others:
        with p.w.login(a) as s:
            verify_actor(a, s, expected)


def verify_actor(actor, session, expected):
    """Run all catalogue checks within the current actor's normal login."""
    require(len(expected)==3,'official image count changed')
    mine=actor['username']==p.student
    items=p.identity.api(session,p.platform+'/workspace-images')['items']
    official=[i for i in items if 'personal_image_id' not in i]
    private=[i for i in items if i not in official]
    require(sorted(official,key=lambda x:x['environment'])==sorted(expected,key=lambda x:x['environment']),
            'official catalog changed')
    require(len(private)==int(mine),'pilot catalog scope')
    if mine:
        item,=private
        require(item['personal_image_id']==review.IMAGE and item['template_version_id']==version
                and item['visibility']=='private' and item['pin_version'] is True and item['jupyter'] is True
                and item['pool']=='cpu' and not item['default'],'candidate mismatch')
    flags=p.identity.api(session,p.platform+'/personal-images/capabilities')
    require(flags['enabled']==mine and flags['review_enabled']==(actor['username']=='r8-admin')
            and flags['private_only'] and not flags['upload_enabled'],'permission changed')
    require(session.get(p.identity.base+p.platform+'/personal-images',timeout=12,allow_redirects=False).status_code==
            (200 if mine else 403),'permission changed')
    require(p.identity.api(session,p.platform+'/me')['subject']['status']=='active','inactive user')
    print('PASS',actor['username'],'official',len(official),'private',len(private))


def main(mode):
    require(mode in ('--verify','--release','--check'),'use --verify, --check or --release')
    require(tpl.checked_version(tpl.build())==version,'candidate drift')
    if mode=='--verify':
        return verify()
    first.owner()
    before=current(app,app)
    applied=before['metadata']['annotations'].get(first.annotation)
    if applied==digest:
        return verify()
    require(applied==tpl.policy_sha,'unexpected installed version')
    first.verify()
    body=(tpl.folder/'bin/policy-pinned').read_bytes()
    pack=Release(app,app,body,digest)
    after=pack.template(before)
    env=after['spec']['containers'][0]['env']
    require({v['name']:v.get('value') for v in env if v['name'].startswith('LAB_POLICY_PERSONAL_IMAGE')}==
        {'LAB_POLICY_PERSONAL_IMAGES_ENABLED':'true','LAB_POLICY_PERSONAL_IMAGE_PILOT_OWNER':tpl.owner},'pilot flag drift')
    env.append(dict(name='LAB_POLICY_PERSONAL_IMAGE_PILOT_VERSION',value=version))
    pack.install(dry=mode=='--check')
    deploy(app,app,before,after,verify,dry=True)
    if mode=='--release':
        pack.smoke(after,['/bin/sh','-ec','''output=$(/opt/lab-release/app 2>&1) && exit 1
case "$output" in *"LAB_POLICY_DATABASE_URL is required"*) exit 0;; *) exit 1;; esac'''])
        deploy(app,app,before,after,verify)


if __name__=='__main__':
    main(sys.argv[1] if len(sys.argv)==2 else '')
