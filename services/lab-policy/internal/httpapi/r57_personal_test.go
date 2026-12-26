package httpapi_test

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strconv"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/artifact"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func TestR57PersonalImageUploadAdminAndWorkspaceImages(t *testing.T) {
	var mu sync.Mutex
	states := map[string]map[string]any{}
	w3 := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		defer mu.Unlock()
		parts := strings.Split(strings.Trim(r.URL.Path, "/"), "/")
		id := ""
		if len(parts) >= 3 {
			id = parts[2]
		}
		state := states[id]
		w.Header().Set("Content-Type", "application/json")
		switch {
		case r.Method == http.MethodPut && len(parts) == 3:
			if state == nil {
				state = map[string]any{"id": id, "status": "uploading", "offset": 0}
			}
			var in struct {
				SizeBytes int64  `json:"size_bytes"`
				Source    string `json:"source"`
			}
			_ = json.NewDecoder(r.Body).Decode(&in)
			state["size_bytes"] = in.SizeBytes
			if in.Source == "registry" {
				state["status"] = "checking"
			}
			states[id] = state
			_ = json.NewEncoder(w).Encode(state)
		case r.Method == http.MethodGet && len(parts) == 3:
			_ = json.NewEncoder(w).Encode(state)
		case r.Method == http.MethodPut && len(parts) == 4 && parts[3] == "chunks":
			raw, _ := io.ReadAll(r.Body)
			state["offset"] = int64(len(raw))
			hashes, _ := state["chunk_hashes"].([]any)
			hashes = append(hashes, r.Header.Get("X-Chunk-SHA256"))
			state["chunk_hashes"] = hashes
			_ = json.NewEncoder(w).Encode(map[string]any{"offset": len(raw)})
		case r.Method == http.MethodPost && parts[len(parts)-1] == "complete":
			state["status"] = "verified"
			state["digest"] = "sha256:" + strings.Repeat("a", 64)
			state["jupyter"] = true
			state["checks"] = []map[string]any{{"name": "manifest", "ok": true, "message": "ok"}}
			_ = json.NewEncoder(w).Encode(state)
		case r.Method == http.MethodPost && parts[len(parts)-1] == "retry":
			state["status"] = "checking"
			_ = json.NewEncoder(w).Encode(state)
		case r.Method == http.MethodPost && parts[len(parts)-1] == "revoke":
			state["status"] = "revoked"
			_ = json.NewEncoder(w).Encode(state)
		default:
			http.NotFound(w, r)
		}
	}))
	defer w3.Close()
	checkImageFlow(t, imageFlow{storage: artifact.Client{URL: w3.URL, Token: "w3-write"}, data: []byte("hello")})
}

// Test the same owner, approval, admission and withdrawal contract with either
// a local in-process store or the separate image services.
type imageFlow struct {
	storage              artifact.Client
	data                 []byte
	finish               func(*env, *model.PersonalImage, string)
	expectPrepareFailure bool
}

func checkImageFlow(t *testing.T, flow imageFlow) {
	t.Helper()
	e, cpu, _, _, _, _ := imageEnv(t)
	e.srv.PersonalImagesEnabled = true
	e.srv.PersonalImagesRegistries = []string{"registry.lab.local/"}
	e.srv.PersonalImagesMaxBytes = 64 << 20
	e.coder.richParams[cpu.tplVersion] = append(e.coder.richParams[cpu.tplVersion], coder.RichParameter{Name: "personal_image_id", Type: "string"})
	admin, member, other := uuid.New(), uuid.New(), uuid.New()
	adminTok := e.login(t, coder.User{ID: admin, Username: "r57-admin", Status: "active"})
	memberTok := e.login(t, coder.User{ID: member, Username: "r57-member", Status: "active"})
	otherTok := e.login(t, coder.User{ID: other, Username: "r57-other", Status: "active"})
	if err := e.st.BootstrapAdmin(context.Background(), admin, "r57-admin"); err != nil {
		t.Fatal(err)
	}
	e.srv.ImageStorage = flow.storage
	// Capabilities are available while enabled and configured.
	code, raw := e.userDo(t, http.MethodGet, "/api/v2/lab/platform/personal-images/capabilities", memberTok, nil)
	if code != 200 || !strings.Contains(string(raw), `"enabled":true`) || !strings.Contains(string(raw), `"chunk_bytes":8388608`) {
		t.Fatalf("capabilities: %d %s", code, raw)
	}
	code, raw = e.userDo(t, http.MethodPost, "/api/v2/lab/platform/personal-images", memberTok, map[string]any{
		"name": "My CPU image", "pool": "cpu", "source": "upload", "size_bytes": len(flow.data), "allow_public": true})
	if code != http.StatusCreated {
		t.Fatalf("create: %d %s", code, raw)
	}
	var created struct {
		ID     string `json:"id"`
		Status string `json:"status"`
		Offset int64  `json:"offset"`
	}
	_ = json.Unmarshal(raw, &created)
	if created.Status != "uploading" || created.Offset != 0 {
		t.Fatalf("created: %s", raw)
	}
	// Non-owner cannot probe the private ID.
	if code, _ := e.userDo(t, http.MethodGet, "/api/v2/lab/platform/personal-images/"+created.ID, otherTok, nil); code != http.StatusNotFound {
		t.Fatalf("non-owner probe: %d", code)
	}
	imgID, err := uuid.Parse(created.ID)
	if err != nil {
		t.Fatal(err)
	}
	upload := &model.PersonalImage{ID: imgID}
	for start := 0; start < len(flow.data); start += artifact.ChunkBytes {
		end := min(start+artifact.ChunkBytes, len(flow.data))
		code, raw = imageChunk(t, e, memberTok, upload, "offset="+strconv.Itoa(start), flow.data[start:end])
		var progress struct {
			Offset int `json:"offset"`
		}
		if code != 200 || json.Unmarshal(raw, &progress) != nil || progress.Offset != end {
			t.Fatalf("chunk: %d %s", code, raw)
		}
	}
	code, raw = e.userDo(t, http.MethodPost, "/api/v2/lab/platform/personal-images/"+created.ID+"/complete", memberTok, map[string]any{})
	if code != 200 || !strings.Contains(string(raw), `"status":"checking"`) || !strings.Contains(string(raw), created.ID) {
		t.Fatalf("complete: %d %s", code, raw)
	}
	// A second tab still shows the upload dialog after this one finished.
	cancel := "/api/v2/lab/platform/personal-images/" + created.ID + "/revoke?expected_status=uploading"
	if code, _ := e.userDo(t, http.MethodPost, cancel, otherTok, map[string]any{}); code != http.StatusNotFound {
		t.Fatalf("foreign conditional cancellation: %d", code)
	}
	for _, suffix := range []string{"", "&expected_status=checking"} {
		if code, _ := e.userDo(t, http.MethodPost, cancel+suffix, memberTok, map[string]any{}); code != http.StatusConflict {
			t.Fatalf("stale cancellation should leave verification running: %d", code)
		}
	}
	img, _ := e.st.GetPersonalImage(context.Background(), imgID)
	if img == nil || img.Status != "checking" {
		t.Fatalf("after complete: %+v", img)
	}
	finishJob := func(action string, result store.ImageJobResult) {
		t.Helper()
		if flow.finish != nil {
			flow.finish(e, img, action)
			return
		}
		lease, err := e.st.ClaimPersonalImageJob(context.Background(), "r57-test", []string{"lab-t4-01"}, time.Minute, e.now)
		if err != nil || lease == nil || lease.ID != img.ID || lease.Action != action || lease.Digest != img.Digest {
			t.Fatalf("claim %s: %v %v", action, lease, err)
		}
		if ok, err := e.st.CommitPersonalImageJob(context.Background(), *lease, result, e.now); err != nil || !ok {
			t.Fatalf("commit %s: %v %v", action, ok, err)
		}
	}
	finishJob("probe", store.ImageJobResult{OK: true, Jupyter: true, Checks: []model.PersonalImageCheck{{Name: "runtime", OK: true}}})
	img, err = e.st.GetPersonalImage(context.Background(), imgID)
	if err != nil || img == nil || img.Status != "pending" || !img.Jupyter {
		t.Fatalf("probe: %+v %v", img, err)
	}
	code, raw = e.userDo(t, http.MethodGet, "/api/v2/lab/platform/admin/personal-images", adminTok, nil)
	if code != 200 || !strings.Contains(string(raw), `"owner_id":"`+member.String()+`"`) || !strings.Contains(string(raw), `"owner_label"`) || !strings.Contains(string(raw), `"checks"`) || !strings.Contains(string(raw), `"digest":"sha256:`) {
		t.Fatalf("admin list: %d %s", code, raw)
	}
	digest := img.Digest
	code, raw = e.userDo(t, http.MethodPost, "/api/v2/lab/platform/admin/personal-images/"+created.ID+"/approve", adminTok, map[string]any{"digest": digest, "reason": "reviewed"})
	if code != 200 || !strings.Contains(string(raw), `"status":"preparing"`) {
		t.Fatalf("approve: %d %s", code, raw)
	}
	finishJob("prepare", store.ImageJobResult{OK: true, ImageRef: "lab.local/personal@" + img.Digest, Nodes: []string{"lab-t4-01"}})
	img, err = e.st.GetPersonalImage(context.Background(), imgID)
	if err != nil || img == nil {
		t.Fatalf("missing image after prepare: %v", err)
	}
	if flow.expectPrepareFailure {
		if img.Status != "failed" || img.WorkspaceReady() || img.ImageRef != "" || img.Environment != "" {
			t.Fatalf("unverified prepare: %+v", img)
		}
		return
	}
	if !img.WorkspaceReady() || !img.Jupyter || img.Digest != digest {
		t.Fatalf("prepare changed probe: %+v", img)
	}
	// Trusted Coder build parameter resolves the personal image for admission.
	readyHome(t, e.st, member)
	tpl := uuid.New()
	if err := e.st.MapTemplate(context.Background(), tpl, model.PoolCPU); err != nil {
		t.Fatal(err)
	}
	if err := e.st.UpsertNamespaceStatus(context.Background(), model.NamespaceStatusRow{CoderUserID: member, Namespace: model.NamespaceFor(member), Ready: true, Applied: 1, Revision: 1}, e.now); err != nil {
		t.Fatal(err)
	}
	admitPersonal := func(personalID string) (int, []byte) {
		ws, build := uuid.New(), uuid.New()
		wsObj := coder.Workspace{ID: ws, OwnerID: member, TemplateID: tpl, Name: "r57-personal"}
		buildObj := coder.Build{ID: build, WorkspaceID: ws, WorkspaceOwnerID: member, TemplateVersionID: uuid.New(), Transition: "start"}
		e.coder.ws[ws] = wsObj
		e.coder.builds[build] = buildObj
		e.coder.params[build] = []coder.Parameter{{Name: "cpu", Value: "1"}, {Name: "memory", Value: "2"}, {Name: "gpu_count", Value: "0"}, {Name: "scratch_gib", Value: "0"}, {Name: "personal_image_id", Value: personalID}}
		return e.serviceDo(t, http.MethodPost, "/internal/v1/workspaces/admit", provisionerToken, map[string]any{"api_version": "lab.internal/v1", "kind": "WorkspaceAdmitRequest", "coder_user_id": member, "workspace_id": ws, "template_id": tpl, "template_version_id": buildObj.TemplateVersionID, "build_id": build, "transition": "start"})
	}
	e.srv.PersonalImagePilotOwner = other
	code, raw = admitPersonal(created.ID)
	if code != http.StatusForbidden {
		t.Fatalf("pilot admitted out-of-scope workspace: %d %s", code, raw)
	}
	code, raw = e.userDo(t, http.MethodGet, "/api/v2/lab/platform/workspace-images", memberTok, nil)
	if code != 200 || strings.Contains(string(raw), created.ID) {
		t.Fatalf("pilot leaked owner catalog: %d %s", code, raw)
	}
	e.srv.PersonalImagePilotOwner = member
	storageURL := e.srv.ImageStorage.URL
	e.srv.ImageStorage.URL = ""
	code, raw = e.userDo(t, http.MethodGet, "/api/v2/lab/platform/personal-images/capabilities", memberTok, nil)
	if code != 200 || !strings.Contains(string(raw), `"upload_enabled":false`) {
		t.Fatalf("missing read-only capability: %d %s", code, raw)
	}
	code, raw = e.userDo(t, http.MethodGet, "/api/v2/lab/platform/personal-images", memberTok, nil)
	if code != 200 || !strings.Contains(string(raw), created.ID) {
		t.Fatalf("ready image unavailable with storage offline: %d %s", code, raw)
	}
	e.srv.ImageStorage.URL = storageURL
	candidate := uuid.New()
	e.srv.PersonalImagePilotVersion = candidate
	code, raw = admitPersonal(created.ID)
	if code != 403 {
		t.Fatalf("non-pilot template version: %d %s", code, raw)
	}
	e.coder.templates[cpu.tplVersion] = coder.TemplateVersion{ID: cpu.tplVersion, TemplateID: cpu.tplID}
	e.coder.templates[candidate] = coder.TemplateVersion{ID: candidate, TemplateID: uuid.New()}
	e.coder.richParams[candidate] = e.coder.richParams[cpu.tplVersion]
	code, raw = e.userDo(t, http.MethodGet, "/api/v2/lab/platform/workspace-images", memberTok, nil)
	if code != 200 || strings.Contains(string(raw), created.ID) {
		t.Fatalf("unrelated version: %d %s", code, raw)
	}
	e.coder.templates[candidate] = coder.TemplateVersion{ID: candidate, TemplateID: cpu.tplID}
	code, raw = e.userDo(t, http.MethodGet, "/api/v2/lab/platform/workspace-images", memberTok, nil)
	if code != 200 || !strings.Contains(string(raw), created.ID) || !strings.Contains(string(raw), candidate.String()) ||
		!strings.Contains(string(raw), `"pin_version":true`) {
		t.Fatalf("pilot version: %d %s", code, raw)
	}
	e.srv.PersonalImagePilotVersion = uuid.Nil
	code, raw = e.userDo(t, http.MethodPost, "/api/v2/lab/platform/admin/personal-images/"+created.ID+"/publish", adminTok, map[string]any{"digest": digest, "reason": "publish"})
	if code != http.StatusForbidden {
		t.Fatalf("personal pilot published: %d %s", code, raw)
	}
	// A catalog or admission request must refuse a mismatched stored reference.
	setRef := func(digest string) {
		t.Helper()
		if _, err := e.st.Pool().Exec(context.Background(), `UPDATE personal_images SET image_ref=$2 WHERE id=$1`, imgID, "lab.local/personal@"+digest); err != nil {
			t.Fatal(err)
		}
	}
	setRef("sha256:" + strings.Repeat("b", 64))
	if status, _ := admitPersonal(created.ID); status != http.StatusForbidden {
		t.Fatalf("digest drift admitted: %d", status)
	}
	if status, raw := e.userDo(t, http.MethodGet, "/api/v2/lab/platform/workspace-images", memberTok, nil); status != 200 || strings.Contains(string(raw), created.ID) {
		t.Fatalf("drift listed: %d %s", status, raw)
	}
	setRef(img.Digest)
	code, raw = admitPersonal(created.ID)
	if code != http.StatusOK || !strings.Contains(string(raw), `"personal_image_id":"`+created.ID+`"`) || !strings.Contains(string(raw), `"personal_image_ref":"lab.local/personal@`+digest+`"`) || !strings.Contains(string(raw), `"personal_image_jupyter":true`) {
		t.Fatalf("admission personal: %d %s", code, raw)
	}
	code, raw = e.userDo(t, http.MethodGet, "/api/v2/lab/platform/workspace-images", memberTok, nil)
	if code != 200 || strings.Contains(string(raw), `"gpu_type_ids":null`) || !strings.Contains(string(raw), `"kind":"personal"`) || !strings.Contains(string(raw), `"personal_image_id":"`+created.ID+`"`) || !strings.Contains(string(raw), `"environment":"pi-`+strings.ReplaceAll(created.ID, "-", "")+`"`) {
		t.Fatalf("private image absent from owner catalog %d %s", code, raw)
	}
	e.srv.PersonalImagePilotOwner = uuid.Nil
	// Publish only after ready; then another member sees it.
	code, raw = e.userDo(t, http.MethodPost, "/api/v2/lab/platform/admin/personal-images/"+created.ID+"/publish", adminTok, map[string]any{"digest": digest, "reason": "publish"})
	if code != 200 || !strings.Contains(string(raw), `"visibility":"public"`) {
		t.Fatalf("publish: %d %s", code, raw)
	}
	code, raw = e.userDo(t, http.MethodGet, "/api/v2/lab/platform/workspace-images", otherTok, nil)
	if code != 200 || !strings.Contains(string(raw), `"personal_image_id":"`+created.ID+`"`) {
		t.Fatalf("public personal image missing: %d %s", code, raw)
	}
	// Admin revoke removes it from the catalog and preserves the owner's row.
	code, raw = e.userDo(t, http.MethodPost, "/api/v2/lab/platform/admin/personal-images/"+created.ID+"/revoke", adminTok, map[string]any{"reason": "security"})
	if code != 200 || !strings.Contains(string(raw), `"status":"revoked"`) {
		t.Fatalf("admin revoke: %d %s", code, raw)
	}
	code, raw = e.userDo(t, http.MethodGet, "/api/v2/lab/platform/workspace-images", otherTok, nil)
	if code != 200 || strings.Contains(string(raw), `"personal_image_id":"`+created.ID+`"`) {
		t.Fatalf("revoked personal image visible: %d %s", code, raw)
	}
	code, raw = e.userDo(t, http.MethodGet, "/api/v2/lab/platform/personal-images/"+created.ID, memberTok, nil)
	if code != 200 || !strings.Contains(string(raw), `"status":"revoked"`) {
		t.Fatalf("owner revoke view: %d %s", code, raw)
	}
	code, raw = admitPersonal(created.ID)
	if code != http.StatusForbidden {
		t.Fatalf("revoked personal image admitted: %d %s", code, raw)
	}
}
