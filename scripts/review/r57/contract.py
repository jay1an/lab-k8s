"""Round one regression assertions. Run only in a disposable Policy checkout."""
from pathlib import Path
src=Path('internal/httpapi/r57_personal_test.go').read_text()
src=src.replace('TestR57PersonalImageUploadAdminAndWorkspaceImages','TestR57CombinedContract')
src=src.replace('// Publish only after ready;', '''if strings.Contains(string(raw),`"gpu_type_ids":null`){ t.Errorf("CPU array null; web validImage will discard row") }
 // Publish only after ready;''').replace('code, raw = admitPersonal(created.ID)','''code, raw = admitPersonal(created.ID)
if code == 200 && !strings.Contains(string(raw), "lab.local/personal@"+img.Digest){t.Errorf("admitted reference differs from reviewed digest") }''',1)
Path('internal/httpapi/r57_combined_test.go').open("x").write(src)
