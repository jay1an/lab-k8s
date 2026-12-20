"""Standalone QA on a composed tree, fresh loopback KC/PG and Runtime fake Coder."""
from pathlib import Path
import os,sys,tempfile,subprocess as sp
from contextlib import ExitStack

root=Path(__file__).resolve().parents[3]
tree=Path(sys.argv[1]).resolve()
sys.path.insert(0,str(root/'scripts/operations'))
import exchange_identity_trial as trial

with ExitStack() as stack:
    work=Path(stack.enter_context(tempfile.TemporaryDirectory(prefix='r50joint-')))
    # Use the same disposable setup as the live trial, substituting candidate Go packages.
    code=(root/'scripts/operations/exchange_identity_trial.py').read_text().split("if __name__")[0]
    code=code.replace("root=ROOT/'services/lab-policy'","root=tree/'services/lab-policy'").replace(
        "ROOT/'scripts/review/r50/chain.go.txt'","work/'chain.go.txt'").replace(
        "env.update(TRIAL_IDP", "env.update(TRIAL_TMP=str(work),TRIAL_IDP")
    code=code.replace("    def observe(disable=False):","""    group=s.post(realm+'/groups',json=dict(name='students'),timeout=10)
    group.raise_for_status()
    s.put(endpoint+'/groups/'+group.headers['Location'].split('/')[-1],timeout=10).raise_for_status()
    def observe(disable=False):""").replace("        return user['enabled']","""        (work/'token').write_text(s.headers['Authorization'][7:])
        return user['enabled']""")
    scope=dict(vars(trial),tree=tree)
    exec(code,scope)
    go=(root/'scripts/review/r50/chain.go.txt').read_text().replace('"context"','"context"; "encoding/json"; "lab.internal/lab-policy/internal/exchangesync"')
    i=go.index('got, err := st.SyncExchangeStatus')
    j=go.index('snapshot, err :=',i)
    go=go[:i]+"""token,err:=os.ReadFile(os.Getenv("TRIAL_TMP")+"/token")
        if err!=nil {t.Fatal(err)}
        synced,err:=exchangesync.New(exchangesync.Config{Enabled:true,Issuer:rec.Issuer,Subject:rec.Subject,StorageID:sid,Group:"/students",AdminURL:rec.Issuer[:len(rec.Issuer)-len("/realms/rehearsal")]+"/admin/realms/rehearsal",Token:string(token),Timeout:10*time.Second}).Sync(ctx,st)
        if err!=nil || !synced.Revocation.FullAccountDisabled || synced.GenerationAfter!=2 || !synced.GroupPresent { t.Fatal("identity sync",err,synced.Reason) }
    }
    """+go[j:]
    go=go.replace('t.Log("PASS phase', '''b,err:=json.Marshal(row)
            if err!=nil {t.Fatal(err)}
            if err=os.WriteFile(os.Getenv("TRIAL_TMP")+"/row",b,0600);err!=nil {t.Fatal(err)}
            t.Log("PASS phase''')
    (work/'chain.go.txt').write_text(go)
    sync=scope['policy'](stack,work)
    issuer,sub,observe=scope['identity'](stack,work)
    for disabled in [False,True,True]:
        sync(issuer,sub,'11111111-1111-4111-8111-111111111111','00000000-0000-0000-0000-000000000065',
             'pvc-00000000-0000-0000-0000-000000000065',observe(disabled))
    import json
    import runpy
    platform=tree/'deploy/platform/exchange_longhorn'
    fixture=json.loads((platform/'tests/fixtures.json').read_text())[0]
    fixture['binding']['coder_uuid']='11111111-1111-4111-8111-111111111111'
    claim=runpy.run_path(str(platform/'contract.py'))['pending_pvc'](fixture,True)
    (work/'claim').write_text(json.dumps(claim))
    (work/'qa.txt').write_text('''package offboard
import ("context";"encoding/json";"testing";"os")
func TestJoinedReplacedVolume(t *testing.T) {
    e,k,c,_,_:=newFixture()
    annotations:=k.namespace["metadata"].(map[string]any)["annotations"].(map[string]any)
    annotations["lab.example/exchange-pvc-uid"]="00000000-0000-0000-0000-000000000099"
    annotations["lab.example/exchange-volume-handle"]="pvc-00000000-0000-0000-0000-000000000099"
    _,_=e.Reconcile(context.Background())
    if c.stops!=0 || c.suspends!=0 { t.Errorf("replaced volume stops=%d suspends=%d",c.stops,c.suspends) }
}
func TestJoinedDisabled(t *testing.T) { runDisabled(t,false) }
func TestJoinedBoundBeforeDisable(t *testing.T) { runDisabled(t,true) }
func runDisabled(t *testing.T,bound bool) {
    e,k,c,p,_:=newFixture()
    b,err:=os.ReadFile(os.Getenv("JOINED"))
    if err!=nil {t.Fatal(err)}
    if err=json.Unmarshal(b,&p.state.Users[0]);err!=nil {t.Fatal(err)}
    if bound {
        pvc,err:=os.ReadFile(os.Getenv("CLAIM"))
        if err!=nil { t.Fatal(err) }
        var claim map[string]any
        if err=json.Unmarshal(pvc,&claim);err!=nil { t.Fatal(err) }
        meta:=claim["metadata"].(map[string]any)
        meta["uid"]=p.state.Users[0].Exchange.PVCUID
        claim["status"]=map[string]any{"phase":"Bound"}
        claim["spec"].(map[string]any)["volumeName"]=p.state.Users[0].Exchange.VolumeHandle
        k.pvc=claim
        t.Log("PVC created at",meta["annotations"].(map[string]any)["lab.example/generation"],"policy now",p.state.Users[0].Exchange.Generation)
    }
    c.afterStop=func(string){ k.pods=nil }
    statuses,err:=e.Reconcile(context.Background())
    t.Log("result",err,"stops",c.stops,"suspends",c.suspends)
    if err!=nil {t.Fatal(err)}
    t.Log("policy status",p.state.Users[0].Status,"stops",c.stops,"suspends",c.suspends,statuses[0].Account.State)
    if c.suspends!=1 || c.stops!=1 {t.Error("missing account suspension or stop")}
}''')
    runtime=tree/'services/lab-runtime'
    overlay=work/'rt.json'
    overlay.write_text(json.dumps({'Replace':{str(runtime/'internal/offboard/joined_test.go'):str(work/'qa.txt')}}))
    sp.run([root.parent/'tools/go/bin/go','test','-overlay',overlay,'-run','TestJoined','-count=1','-v','./internal/offboard'],
           cwd=runtime,env=dict(os.environ,JOINED=str(work/'row'),CLAIM=str(work/'claim')),check=True)
