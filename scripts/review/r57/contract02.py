"""Repeat the R57 admission regression with a deliberately mismatched stored ref in disposable PG."""
from pathlib import Path
src = Path('internal/httpapi/r57_personal_test.go').read_text().replace('TestR57PersonalImageUploadAdminAndWorkspaceImages','TestR57SecondContract')
anchor='code, raw = admitPersonal(created.ID)'
assert anchor in src
src=src.replace(anchor,'''setRef := func(d string) {
 if err:=e.st.UpdatePersonalImage(context.Background(),img.ID,map[string]any{"image_ref":"lab.local/personal@"+d});err!=nil{t.Fatal(err)}
}
setRef("sha256:"+strings.Repeat("b",64))
if status,_:=admitPersonal(created.ID);status!=403{t.Fatalf("expected 403 on digest drift, got %d",status)}
setRef(img.Digest)
'''+anchor,1)
src=src.replace('// Publish only after ready;', '''if strings.Contains(string(raw),`"gpu_type_ids":null`){t.Fatal("CPU array null")}
 // Publish only after ready;''')
with Path('internal/httpapi/r57_contract02_test.go').open('x') as f:
    f.write(src)
