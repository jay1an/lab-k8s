#!/usr/bin/env python3
"""Isolated HTTP/API test for the lab_library Nextcloud app and staged publisher hook."""
import hashlib, json, os, pathlib, re, shutil, subprocess, sys, time
import requests
from integration_test import Case
HERE=pathlib.Path(__file__).resolve().parent

def token_from(html):
    for pattern in (r'data-requesttoken="([^"]+)"', r'<input[^>]+name="requesttoken"[^>]+value="([^"]+)"', r'"requesttoken"\s*:\s*"([^"]+)"'):
        m=re.search(pattern,html)
        if m: return m.group(1)
    raise RuntimeError('request token not found')

def login(case, user, password):
    s=requests.Session(); base=case.base
    r=s.get(base+"/login"); token=token_from(r.text)
    r=s.post(base+"/login",data={"user":user,"password":password,"requesttoken":token},headers={"Origin":base,"requesttoken":token},allow_redirects=True)
    page=s.get(base+"/index.php/apps/lab_library/datasets")
    if page.status_code!=200: raise RuntimeError("app page %s: %s"%(page.status_code,page.text[:200]))
    return s, token_from(page.text)

def upload(session, base, token, library, path, name, content, chunk_size, only_chunks=None):
    headers={"requesttoken":token}
    r=session.post(base+"/index.php/apps/lab_library/api/init",data={"library":library,"path":path,"name":name,"size":len(content)},headers=headers)
    if r.status_code!=200: raise RuntimeError("init %s %s"%(r.status_code,r.text[:200]))
    init=r.json(); job=init["job_id"]; chunk=init["chunk_size"]
    total=(len(content)+chunk-1)//chunk
    for index in range(total):
        if only_chunks is not None and index not in only_chunks: continue
        blob=content[index*chunk:(index+1)*chunk]
        r=session.post(base+"/index.php/apps/lab_library/api/chunk",params={"job_id":job,"index":index},data=blob,headers={**headers,"Content-Type":"application/octet-stream"})
        if r.status_code!=200: raise RuntimeError("chunk %s %s"%(r.status_code,r.text[:200]))
    if only_chunks is None:
        r=session.post(base+"/index.php/apps/lab_library/api/complete",data={"job_id":job},headers=headers)
        if r.status_code!=200: raise RuntimeError("complete %s %s"%(r.status_code,r.text[:200]))
    return job, total

def status(session, base, token, job):
    r=session.get(base+"/index.php/apps/lab_library/api/status",params={"job_id":job},headers={"requesttoken":token})
    if r.status_code!=200: raise RuntimeError("status %s %s"%(r.status_code,r.text[:200]))
    return r.json()

def run_publisher(case, staging):
    config=case.root/"publisher-app.json"
    config.write_text(json.dumps({
        "inbox_root":str(case.instance/"data"), "nas_root":str(case.nas),
        "staging_root":str(case.nas/".staging"), "state_dir":str(case.root/"publisher-state"),
        "staged_jobs_root":str(staging/"jobs"), "staged_files_root":str(staging/"files"),
        "submit_members_command":[str(case.instance/"php"),str(case.instance/"nextcloud/occ"),"group:list","--output=json"],
        "submit_group":"lab-students", "settle_seconds":0,
        "refresh_command":[str(case.instance/"php"),str(case.instance/"nextcloud/occ"),"files:scan","--all"],
    }))
    result=subprocess.run([sys.executable,str(HERE/"publisher.py"),"--config",str(config),"--once"],cwd=case.instance/"nextcloud",capture_output=True,text=True,timeout=300)
    if result.returncode!=0: raise RuntimeError("publisher failed: "+result.stderr[-500:]+result.stdout[-500:])
    return result.stdout.strip().splitlines()

def main():
    case=Case("/home/jay1an/coder/development/target/review-r45.Q8MXYK2w")
    try:
        case.setup(); base=case.base
        (case.nas/".staging").mkdir()
        app=case.instance/"nextcloud/apps/lab_library"
        if app.exists(): shutil.rmtree(app)
        shutil.copytree(HERE/"app",app)
        case.occ("app:enable","lab_library")
        staging=case.root/"app-staging"; staging.mkdir(); (staging/"files").mkdir(); (staging/"jobs").mkdir(); (staging/"chunks").mkdir()
        for key,value in (("staging_root",str(staging)),("student_group","lab-students"),("admin_group","lab-library-admins"),("chunk_size","5242880")):
            case.occ("config:app:set","lab_library",key,"--value="+value)
        case.occ("group:add","lab-teachers")
        env=dict(os.environ,OC_PASS="Tmp-Teacher-9x")
        result=subprocess.run([str(case.instance/"php"),str(case.instance/"nextcloud/occ"),"user:add","--password-from-env","--display-name","teacher","teacher","--group","lab-teachers"],cwd=case.instance,env=env,capture_output=True,text=True)
        if result.returncode!=0: raise RuntimeError(result.stderr)
        s,token=login(case,"student1","Tmp-Student1-9x"); s2,token2=login(case,"student2","Tmp-Student2-9x")
        _,nav_token=login(case,"student1","Tmp-Student1-9x")
        page=s.get(base+"/index.php/apps/lab_library/datasets"); nav=s.get(base+"/index.php/apps/files/?dir=/datasets")
        r=s2.get(base+"/index.php/apps/lab_library/datasets"); teacher_token=None
        # teacher ordinary account: page should render but API deny
        ts=requests.Session(); rr=ts.get(base+"/login"); tt=token_from(rr.text); ts.post(base+"/login",data={"user":"teacher","password":"Tmp-Teacher-9x","requesttoken":tt},headers={"Origin":base,"requesttoken":tt},allow_redirects=True)
        tpage=ts.get(base+"/index.php/apps/lab_library/datasets"); ttoken=token_from(tpage.text)
        denied=ts.post(base+"/index.php/apps/lab_library/api/init",data={"library":"datasets","path":"","name":"denied.txt","size":1},headers={"requesttoken":ttoken})
        results={"page_status":page.status_code,"nav_status":nav.status_code,"page_has_app":'id="lab-library-app"' in page.text,
                 "nav_has_datasets":"公共数据集" in page.text,"nav_has_models":"公共模型" in page.text,
                 "teacher_page_status":tpage.status_code,"teacher_init_status":denied.status_code}
        # app upload -> publisher -> visible
        content=b"app-uploaded-100MiB-check\n"
        job,total=upload(s,base,token,"datasets","","app-upload.txt",content,5242880)
        pre=status(s,base,token,job)
        run_publisher(case,staging)
        post=status(s,base,token,job); pub=case.get("student1","Tmp-Student1-9x","/remote.php/dav/files/student1/datasets/app-upload.txt")[1]
        results.update({"job":job,"pre_status":pre["status"],"post_status":post["status"],"public_bytes":pub==content,
                        "source_cleaned":not (staging/"files"/job).exists(),"job_kept":(staging/"jobs"/(job+".json")).exists(),
                        "chunks_cleaned":not (staging/"chunks"/job).exists()})
        # cross-user public read and existing public modification refused
        other=case.get("student2","Tmp-Student2-9x","/remote.php/dav/files/student2/datasets/app-upload.txt")[0]
        (case.root/"new-data").write_text("x")
        put=case.dav("student1","Tmp-Student1-9x","PUT","/remote.php/dav/files/student1/datasets/app-upload.txt",data=case.root/"new-data")
        results.update({"cross_user_read":other,"public_put":put})
        # conflict from student2 same name, result visible through app
        job2,_=upload(s2,base,token2,"datasets","","app-upload.txt",b"conflict\n",5242880)
        run_publisher(case,staging); conflict=status(s2,base,token2,job2)
        results.update({"conflict_status":conflict["status"],"conflict_message":conflict["message"],
                        "public_old_kept":case.get("student1","Tmp-Student1-9x","/remote.php/dav/files/student1/datasets/app-upload.txt")[1]==content,
                        "conflict_source_kept":(staging/"files"/job2).exists()})
        retry=s2.post(base+"/index.php/apps/lab_library/api/retry",data={"job_id":job2},headers={"requesttoken":token2})
        results["conflict_retry_status"]=retry.status_code
        run_publisher(case,staging)
        results["conflict_retry_public_old_kept"]=case.get("student1","Tmp-Student1-9x","/remote.php/dav/files/student1/datasets/app-upload.txt")[1]==content
        api = base + "/index.php/apps/lab_library/api/"
        def rename(name, previous="app-upload.txt", session=s2, key=token2):
            return session.post(api+"retry",data={"job_id":job2, "name":name, "previous_name":previous},
                                headers={"requesttoken":key}, timeout=10).status_code
        def jobs(session, key, ids):
            return session.get(api+"status",params={"ids":",".join(ids)},headers={"requesttoken":key},timeout=10)
        assert [v["job_id"] for v in jobs(s,token,[job,job2,job]).json()["items"]] == [job]
        assert jobs(s2,token2,[job2]*41).status_code == 400
        assert jobs(ts,ttoken,[job2]).status_code == 403
        assert rename("other.txt",session=s,key=token) == 404
        for invalid in ("", ".", "a/b", ".other", "bad.part", "a\\b", "app-upload.txt", "字"*90):
            assert rename(invalid) == 400
        assert rename("换名.txt",previous="stale.txt") == 409
        assert rename("换名.txt") == 200
        assert rename("其他.txt") == 409
        run_publisher(case,staging)
        new = jobs(s2,token2,[job,job2]).json()["items"]
        assert len(new) == 1 and new[0]["job_id"] == job2 and new[0]["status"] == "published"
        assert new[0]["name"] == "换名.txt" and new[0]["library"] == "datasets" and new[0]["path"] == ""
        assert (case.nas/"datasets"/"换名.txt").read_bytes() == b"conflict\n"
        assert (case.nas/"datasets"/"app-upload.txt").read_bytes() == content
        assert rename("其他.txt",previous="换名.txt") == 409
        results["conflict_rename_without_resend"] = True
        # stale incomplete upload cleanup: TTL 0 then init another job triggers app cleanup of the old job.
        case.occ("config:app:set","lab_library","upload_ttl_seconds","--value=0")
        old_job,_=upload(s,base,token,"datasets","","stale-app.bin",b"stale",5242880,only_chunks=set())
        time.sleep(2)
        new_job,_=upload(s,base,token,"datasets","","new-app.bin",b"new",5242880,only_chunks=set())
        results["stale_incomplete_cleaned"]=not (staging/"jobs"/(old_job+".json")).exists()
        results["fresh_incomplete_kept"]=(staging/"jobs"/(new_job+".json")).exists()
        case.occ("config:app:set","lab_library","upload_ttl_seconds","--value=86400")
        # interrupted chunk upload: one of two chunks; publisher must not publish
        big=b"A"*(6*1024*1024)
        job3,_=upload(s,base,token,"models","","partial-app.bin",big,5242880,only_chunks={0})
        run_publisher(case,staging); st3=status(s,base,token,job3)
        results.update({"interrupted_status":st3["status"],"interrupted_public_exists":(case.nas/"models"/"partial-app.bin").exists()})
        # complete and publish models path
        r=s.post(base+"/index.php/apps/lab_library/api/chunk",params={"job_id":job3,"index":1},data=big[5242880:],headers={"requesttoken":token,"Content-Type":"application/octet-stream"})
        if r.status_code!=200: raise RuntimeError("chunk2 "+r.text[:100])
        r=s.post(base+"/index.php/apps/lab_library/api/complete",data={"job_id":job3},headers={"requesttoken":token})
        if r.status_code!=200: raise RuntimeError("complete2 "+r.text[:100])
        run_publisher(case,staging); results["models_published"]=status(s,base,token,job3)["status"]
        # 100 MiB via app chunks
        large=bytes(range(256))* (100*1024*1024//256)
        jl,total=upload(s,base,token,"datasets","","app-100m.bin",large,5242880)
        run_publisher(case,staging)
        got=case.get("student1","Tmp-Student1-9x","/remote.php/dav/files/student1/datasets/app-100m.bin",timeout=300)
        results.update({"large_chunks":total,"large_status":status(s,base,token,jl)["status"],
                        "large_public":got[0],"large_size":len(got[1]),
                        "large_sha_match":hashlib.sha256(got[1]).digest()==hashlib.sha256(large).digest()})
        # revoke student2: app init denied
        case.occ("group:removeuser","lab-students","student2")
        denied2=s2.post(base+"/index.php/apps/lab_library/api/init",data={"library":"datasets","path":"","name":"revoked.txt","size":1},headers={"requesttoken":token2})
        results["revoked_init_status"]=denied2.status_code
        assert jobs(s2,token2,[job2]).status_code == 403
        assert rename("new.txt") == 403
        print(json.dumps(results,indent=1,sort_keys=True))
        expected={"page_status":200,"nav_status":200,"page_has_app":True,"nav_has_datasets":True,"nav_has_models":True,
                  "teacher_init_status":403,"pre_status":"ready","post_status":"published","public_bytes":True,
                  "source_cleaned":True,"chunks_cleaned":True,"job_kept":True,"cross_user_read":200,"public_put":403,
                  "conflict_status":"conflict","public_old_kept":True,"conflict_source_kept":True,
                  "conflict_retry_status":200,"conflict_retry_public_old_kept":True,"interrupted_status":"uploading",
                  "interrupted_public_exists":False,"models_published":"published","large_status":"published",
                  "large_public":200,"large_size":104857600,"large_sha_match":True,"stale_incomplete_cleaned":True,
                  "fresh_incomplete_kept":True,"revoked_init_status":403}
        bad=[k for k,want in expected.items() if results.get(k)!=want]
        if bad: raise AssertionError("app integration mismatch: "+",".join(bad))
    finally:
        case.cleanup()

if __name__=="__main__": main()
