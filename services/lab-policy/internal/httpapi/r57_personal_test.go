package httpapi_test

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
)

func TestR57PersonalImageUploadAdminAndWorkspaceImages(t *testing.T) {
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
			state["status"] = "uploading"
			state["offset"] = 0
			_ = json.NewEncoder(w).Encode(state)
		case r.Method == http.MethodPost && parts[len(parts)-1] == "revoke":
			state["status"] = "revoked"
			_ = json.NewEncoder(w).Encode(state)
		default:
			http.NotFound(w, r)
		}
	}))
	defer w3.Close()
	e.srv.PersonalImagesW3URL = w3.URL
	e.srv.PersonalImagesW3Token = "w3-write"
	// Capabilities are available while enabled and configured.
	code, raw := e.userDo(t, http.MethodGet, "/api/v2/lab/platform/personal-images/capabilities", memberTok, nil)
	if code != 200 || !strings.Contains(string(raw), `"enabled":true`) || !strings.Contains(string(raw), `"chunk_bytes":8388608`) {
		t.Fatalf("capabilities: %d %s", code, raw)
	}
	code, raw = e.userDo(t, http.MethodPost, "/api/v2/lab/platform/personal-images", memberTok, map[string]any{
		"name": "My CPU image", "pool": "cpu", "source": "upload", "size_bytes": 5, "allow_public": true})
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
	data := []byte("hello")
	sum := sha256.Sum256(data)
	hash := hex.EncodeToString(sum[:])
	req, _ := http.NewRequest(http.MethodPut, e.public.URL+"/api/v2/lab/platform/personal-images/"+created.ID+"/chunks?offset=0", bytes.NewReader(data))
	req.Header.Set("Coder-Session-Token", memberTok)
	req.Header.Set("Content-Type", "application/octet-stream")
	req.Header.Set("X-Chunk-SHA256", hash)
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	body, _ := io.ReadAll(resp.Body)
	resp.Body.Close()
	if resp.StatusCode != 200 || !strings.Contains(string(body), `"offset":5`) {
		t.Fatalf("chunk: %d %s", resp.StatusCode, body)
	}
	code, raw = e.userDo(t, http.MethodPost, "/api/v2/lab/platform/personal-images/"+created.ID+"/complete", memberTok, map[string]any{})
	if code != 200 || !strings.Contains(string(raw), `"status":"checking"`) || !strings.Contains(string(raw), created.ID) {
		t.Fatalf("complete: %d %s", code, raw)
	}
	img, _ := e.st.GetPersonalImage(context.Background(), uuid.MustParse(created.ID))
	if img == nil || img.Status != "checking" {
		t.Fatalf("after complete: %+v", img)
	}
	// Simulate the controlled W1 probe result; the HTTP admin path then approves and prepares.
	lease, _ := e.st.ClaimPersonalImageJob(context.Background(), "r57-test", time.Minute, e.now)
	leaseID := uuid.MustParse(lease["lease_id"].(string))
	_ = e.st.UpdatePersonalImage(context.Background(), img.ID, map[string]any{"status": "pending", "checks": []byte(`[{"name":"manifest","ok":true,"message":"ok"}]`), "jupyter": true, "updated_at": e.now})
	e.st.CompletePersonalImageJob(context.Background(), img.ID, "r57-test", leaseID, "completed", img.Digest, nil, e.now)
	code, raw = e.userDo(t, http.MethodGet, "/api/v2/lab/platform/admin/personal-images", adminTok, nil)
	if code != 200 || !strings.Contains(string(raw), `"owner_id":"`+member.String()+`"`) || !strings.Contains(string(raw), `"owner_label"`) || !strings.Contains(string(raw), `"checks"`) || !strings.Contains(string(raw), `"digest":"sha256:`) {
		t.Fatalf("admin list: %d %s", code, raw)
	}
	digest := img.Digest
	code, raw = e.userDo(t, http.MethodPost, "/api/v2/lab/platform/admin/personal-images/"+created.ID+"/approve", adminTok, map[string]any{"digest": digest, "reason": "reviewed"})
	if code != 200 || !strings.Contains(string(raw), `"status":"preparing"`) {
		t.Fatalf("approve: %d %s", code, raw)
	}
	lease, _ = e.st.ClaimPersonalImageJob(context.Background(), "r57-test", time.Minute, e.now)
	leaseID = uuid.MustParse(lease["lease_id"].(string))
	_ = e.st.UpdatePersonalImage(context.Background(), img.ID, map[string]any{"status": "ready", "image_ref": "lab.local/personal@" + img.Digest, "jupyter": true, "environment": "pi-" + strings.ReplaceAll(created.ID, "-", ""), "updated_at": e.now})
	e.st.CompletePersonalImageJob(context.Background(), img.ID, "r57-test", leaseID, "completed", img.Digest, []string{"lab-t4-01"}, e.now)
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
	storageURL := e.srv.PersonalImagesW3URL
	e.srv.PersonalImagesW3URL = ""
	code, raw = e.userDo(t, http.MethodGet, "/api/v2/lab/platform/personal-images/capabilities", memberTok, nil)
	if code != 200 || !strings.Contains(string(raw), `"upload_enabled":false`) {
		t.Fatalf("missing read-only capability: %d %s", code, raw)
	}
	code, raw = e.userDo(t, http.MethodGet, "/api/v2/lab/platform/personal-images", memberTok, nil)
	if code != 200 || !strings.Contains(string(raw), created.ID) {
		t.Fatalf("ready image unavailable with storage offline: %d %s", code, raw)
	}
	e.srv.PersonalImagesW3URL = storageURL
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
	code, raw = admitPersonal(created.ID)
	if code != http.StatusOK || !strings.Contains(string(raw), `"personal_image_id":"`+created.ID+`"`) || !strings.Contains(string(raw), `"personal_image_ref":"lab.local/personal@sha256:`) || !strings.Contains(string(raw), `"personal_image_jupyter":true`) {
		t.Fatalf("admission personal: %d %s", code, raw)
	}
	code, raw = e.userDo(t, http.MethodGet, "/api/v2/lab/platform/workspace-images", memberTok, nil)
	if code != 200 || !strings.Contains(string(raw), `"kind":"personal"`) || !strings.Contains(string(raw), `"personal_image_id":"`+created.ID+`"`) || !strings.Contains(string(raw), `"environment":"pi-`+strings.ReplaceAll(created.ID, "-", "")+`"`) {
		t.Fatalf("personal visible to other after public? %d %s", code, raw)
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
	_ = model.PoolCPU
}
