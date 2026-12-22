"""Generate regression assertions in a disposable PG test tree, never production."""
from pathlib import Path
src = Path('internal/httpapi/r57_personal_test.go').read_text()
src = src.replace('TestR57PersonalImageUploadAdminAndWorkspaceImages','TestCentralLease03')
anchor='leaseID = uuid.MustParse(lease["lease_id"].(string))'
assert src.count(anchor)==1
src=src.replace(anchor,anchor+'''
 ctx:=context.Background()
 if err:=e.st.SetPersonalImageJobNodes(ctx,img.ID,[]string{"node-a","node-b"},e.now);err!=nil {t.Fatal(err)}
 code,raw=e.userDo(t,http.MethodPost,"/api/v2/lab/platform/admin/personal-images/"+created.ID+"/approve",adminTok,map[string]any{"digest":digest,"reason":"repeat"})
 t.Log("repeat approval",code)
 if _,err:=e.st.GetPersonalImageJob(ctx,img.ID,"prepare",digest,leaseID.String(),e.now);err!=nil {
  t.Error("duplicate approval invalidated current prepare lease")
  lease,_=e.st.ClaimPersonalImageJob(ctx,"r57-test",time.Minute,e.now)
  if lease==nil {t.Fatal("no replacement lease")}
  leaseID=uuid.MustParse(lease["lease_id"].(string))
  if err:=e.st.SetPersonalImageJobNodes(ctx,img.ID,[]string{"node-a","node-b"},e.now);err!=nil {t.Fatal(err)}
 }
 ok,err:=e.st.CommitPersonalImageJob(ctx,img.ID,"r57-test",leaseID,"prepare",digest,true,nil,"lab.local/personal@"+digest,true,[]string{"node-a"},[]string{"node-a"},"",e.now)
 if ok {t.Error("accepted one node for a two-node lease")}
 t.Log("commit result",ok,err)
 return
''')
with Path("internal/httpapi/r57_lease03_test.go").open("x") as out:
    out.write(src)
