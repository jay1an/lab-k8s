"""Round one only. Run from disposable services/lab-policy with Z pointing at combined tree, LAB_POLICY_TEST_DSN set to temporary PG."""
import pathlib,sys,tempfile,threading,subprocess,os
P=pathlib.Path(os.environ['Z'])
sys.path.insert(0,str(P/'deploy/workspace-images/personal-ingest'))
import service,sample_image
with tempfile.TemporaryDirectory() as d:
 d=pathlib.Path(d)
 cfg=service.Settings(d/'store','w3-write','qa-reader',service.Limits(),1<<26,1<<27,1<<28,3600,3600,0,10,[],None,False,2)
 srv=service.IngestServer(('127.0.0.1',0),service.ArtifactService(cfg))
 threading.Thread(target=srv.serve_forever,daemon=True).start()
 data=d/'test.tar'
 digest=sample_image.write_oci(data)
 src=pathlib.Path('internal/httpapi/r57_personal_test.go').read_text()
 src=src[:src.index('var mu sync.Mutex')]+'e.srv.PersonalImagesW3URL="http://127.0.0.1:'+str(srv.server_port)+'"\n'+src[src.index('e.srv.PersonalImagesW3Token'):]
 src=src[:src.index('// Simulate')]+'if img.Digest!="'+digest+'"{t.Fatal("wrong manifest",img.Digest)}\n}'
 src=src.replace('TestR57PersonalImageUploadAdminAndWorkspaceImages','TestR57RealIngest').replace('"net/http/httptest"','"os"').replace('"sync"','').replace('"time"','').replace('"size_bytes": 5','"size_bytes": '+str(data.stat().st_size)).replace('data := []byte("hello")','data,_ := os.ReadFile("'+str(data)+'")').replace('"offset":5','"offset":'+str(data.stat().st_size))
 src=src.replace('"lab.internal/lab-policy/internal/model"',"").replace("adminTok :=","_ =")
 pathlib.Path('internal/httpapi/r57_central_test.go').open("x").write(src)
 sys.exit(subprocess.call(['go','test','./internal/httpapi','-run','TestR57RealIngest','-v','-count=1']))
