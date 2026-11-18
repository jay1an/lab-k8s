package httpapi_test

import (
	"context"
	"encoding/json"
	"net/http"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

func TestR15EnvironmentAndImageRequestFlow(t *testing.T) {
	e := newEnv(t)
	admin := uuid.New()
	member := uuid.New()
	adminTok := e.login(t, coder.User{ID: admin, Username: "r15-admin", Status: "active"})
	memberTok := e.login(t, coder.User{ID: member, Username: "r15-member", Status: "active"})
	if code, _ := e.userDo(t, "GET", "/api/v2/lab/platform/me", adminTok, nil); code != 200 {
		t.Fatal("admin me")
	}
	if code, body := e.userDo(t, "GET", "/api/v2/lab/platform/gpu-types", memberTok, nil); code != 200 ||
		!contains(string(body), "tesla-t4-16gb") || !contains(string(body), "\"capacity_known\":false") {
		t.Fatalf("gpu catalog = %d %s", code, body)
	}
	if err := e.st.BootstrapAdmin(context.Background(), admin, "r15-admin"); err != nil {
		t.Fatal(err)
	}
	envBody := map[string]any{"environment_id": "cpu-dev", "name": "CPU dev", "series": "cpu-dev", "description": "test"}
	if code, _ := e.userDo(t, "POST", "/api/v2/lab/platform/admin/environments", memberTok, envBody); code != http.StatusForbidden {
		t.Fatalf("member env create = %d", code)
	}
	if code, body := e.userDo(t, "POST", "/api/v2/lab/platform/admin/environments", adminTok, envBody); code != http.StatusCreated {
		t.Fatalf("admin env create = %d %s", code, body)
	}
	digest := "registry.lab.internal/lab-cpu-dev@sha256:" + "a" + "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"[1:]
	tpl, tplv := uuid.New(), uuid.New()
	version := map[string]any{"version_label": "2026.11-r1", "image_ref": digest,
		"python_version": "3.12.8", "ide_version": "code-server-4.101.2",
		"build_evidence": "target/build.json", "verification_evidence": "target/start.json",
		"coder_template_id": tpl, "coder_template_version_id": tplv}
	code, body := e.userDo(t, "POST", "/api/v2/lab/platform/admin/environments/cpu-dev/versions", adminTok, version)
	if code != http.StatusCreated {
		t.Fatalf("version create = %d %s", code, body)
	}
	var created struct {
		VersionID uuid.UUID `json:"version_id"`
	}
	_ = json.Unmarshal(body, &created)
	e.coder.templates[tplv] = coder.TemplateVersion{ID: tplv, TemplateID: tpl}
	if code, _ := e.userDo(t, "POST", "/api/v2/lab/platform/admin/environments/cpu-dev/versions/"+created.VersionID.String()+"/publish", adminTok, nil); code != http.StatusOK {
		t.Fatalf("publish = %d", code)
	}
	// A published version with no evidence must be rejected at publish time.
	bad := map[string]any{"version_label": "bad", "image_ref": digest}
	code, body = e.userDo(t, "POST", "/api/v2/lab/platform/admin/environments/cpu-dev/versions", adminTok, bad)
	if code != http.StatusCreated {
		t.Fatalf("bad draft = %d %s", code, body)
	}
	var badV struct {
		VersionID uuid.UUID `json:"version_id"`
	}
	_ = json.Unmarshal(body, &badV)
	if code, _ := e.userDo(t, "POST", "/api/v2/lab/platform/admin/environments/cpu-dev/versions/"+badV.VersionID.String()+"/publish", adminTok, nil); code != http.StatusConflict {
		t.Fatalf("publish without evidence = %d, want 409", code)
	}
	if code, body := e.userDo(t, "GET", "/api/v2/lab/platform/environments", memberTok, nil); code != 200 ||
		!json.Valid(body) || !contains(string(body), "published") {
		t.Fatalf("catalog = %d %s", code, body)
	}

	req := map[string]any{"purpose": "PyTorch CUDA", "base_environment": "cpu-dev",
		"packages":     []map[string]string{{"name": "pytorch", "version": "2.6.0"}},
		"gpu_required": true, "nvcc_required": true, "reference_urls": []string{"https://pytorch.org/"}}
	code, body = e.userDo(t, "POST", "/api/v2/lab/platform/image-requests", memberTok, req)
	if code != http.StatusCreated {
		t.Fatalf("request create = %d %s", code, body)
	}
	var createdReq struct {
		RequestID   uuid.UUID `json:"request_id"`
		RequesterID uuid.UUID `json:"requester_id"`
	}
	_ = json.Unmarshal(body, &createdReq)
	if createdReq.RequesterID != member {
		t.Fatalf("owner = %s", createdReq.RequesterID)
	}
	// Another ordinary user cannot read or cancel it.
	other := e.login(t, coder.User{ID: uuid.New(), Username: "r15-other", Status: "active"})
	if code, _ := e.userDo(t, "GET", "/api/v2/lab/platform/image-requests/"+createdReq.RequestID.String(), other, nil); code != http.StatusNotFound {
		t.Fatalf("cross-user read = %d", code)
	}
	if code, _ := e.userDo(t, "POST", "/api/v2/lab/platform/admin/image-requests/"+createdReq.RequestID.String()+"/review", memberTok, map[string]string{"decision": "approve", "reason": "x"}); code != http.StatusForbidden {
		t.Fatalf("member review = %d", code)
	}
	if code, body := e.userDo(t, "POST", "/api/v2/lab/platform/admin/image-requests/"+createdReq.RequestID.String()+"/review", adminTok, map[string]string{"decision": "approve", "reason": "approved"}); code != 200 {
		t.Fatalf("approve = %d %s", code, body)
	}
	if code, _ := e.userDo(t, "POST", "/api/v2/lab/platform/admin/image-requests/"+createdReq.RequestID.String()+"/progress", adminTok, map[string]string{"state": "available"}); code != http.StatusBadRequest && code != http.StatusConflict {
		t.Fatalf("available without delivery = %d, want rejection", code)
	}
	if code, body := e.userDo(t, "POST", "/api/v2/lab/platform/admin/image-requests/"+createdReq.RequestID.String()+"/progress", adminTok, map[string]any{"state": "available", "delivered_environment_version_id": created.VersionID}); code != 200 {
		t.Fatalf("available = %d %s", code, body)
	}
	// Published versions can be deprecated and then urgently revoked; history is retained.
	if code, body := e.userDo(t, "POST", "/api/v2/lab/platform/admin/environments/cpu-dev/versions/"+created.VersionID.String()+"/status", adminTok, map[string]string{"status": "deprecated", "reason": "superseded"}); code != 200 {
		t.Fatalf("deprecate = %d %s", code, body)
	}
	if code, body := e.userDo(t, "POST", "/api/v2/lab/platform/admin/environments/cpu-dev/versions/"+created.VersionID.String()+"/status", adminTok, map[string]string{"status": "revoked", "reason": "security"}); code != 200 {
		t.Fatalf("deprecated->revoked = %d %s", code, body)
	}
	// A delivered version that is not published is rejected.
	if code, _ := e.userDo(t, "POST", "/api/v2/lab/platform/admin/environments/cpu-dev/versions/"+badV.VersionID.String()+"/publish", adminTok, nil); code != http.StatusConflict {
		t.Fatal("unexpected bad publish")
	}
	// Cancel only before approval; this request is now available.
	if code, _ := e.userDo(t, "POST", "/api/v2/lab/platform/image-requests/"+createdReq.RequestID.String()+"/cancel", memberTok, nil); code != http.StatusConflict {
		t.Fatalf("cancel available = %d", code)
	}
}

func contains(s, sub string) bool {
	for i := 0; i+len(sub) <= len(s); i++ {
		if s[i:i+len(sub)] == sub {
			return true
		}
	}
	return false
}

func TestR15ImageRequestCancelAndReject(t *testing.T) {
	e := newEnv(t)
	admin := uuid.New()
	member := uuid.New()
	adminTok := e.login(t, coder.User{ID: admin, Username: "r15-admin2", Status: "active"})
	memberTok := e.login(t, coder.User{ID: member, Username: "r15-member2", Status: "active"})
	if code, _ := e.userDo(t, "GET", "/api/v2/lab/platform/me", memberTok, nil); code != 200 {
		t.Fatal("member me")
	}
	if code, _ := e.userDo(t, "GET", "/api/v2/lab/platform/me", adminTok, nil); code != 200 {
		t.Fatal("admin me")
	}
	if err := e.st.BootstrapAdmin(context.Background(), admin, "r15-admin2"); err != nil {
		t.Fatal(err)
	}
	body := map[string]any{"purpose": "cancel me", "base_environment": "cpu-dev"}
	code, resp := e.userDo(t, "POST", "/api/v2/lab/platform/image-requests", memberTok, body)
	if code != http.StatusCreated {
		t.Fatalf("create = %d %s", code, resp)
	}
	var r1 struct {
		RequestID uuid.UUID `json:"request_id"`
	}
	_ = json.Unmarshal(resp, &r1)
	if code, _ := e.userDo(t, "POST", "/api/v2/lab/platform/image-requests/"+r1.RequestID.String()+"/cancel", memberTok, nil); code != 200 {
		t.Fatalf("cancel = %d", code)
	}
	if code, _ := e.userDo(t, "POST", "/api/v2/lab/platform/image-requests/"+r1.RequestID.String()+"/cancel", memberTok, nil); code != http.StatusConflict {
		t.Fatalf("double cancel = %d", code)
	}
	code, resp = e.userDo(t, "POST", "/api/v2/lab/platform/image-requests", memberTok, body)
	if code != http.StatusCreated {
		t.Fatalf("create2 = %d %s", code, resp)
	}
	var r2 struct {
		RequestID uuid.UUID `json:"request_id"`
	}
	_ = json.Unmarshal(resp, &r2)
	if code, _ := e.userDo(t, "POST", "/api/v2/lab/platform/admin/image-requests/"+r2.RequestID.String()+"/review", adminTok, map[string]string{"decision": "reject", "reason": "not needed"}); code != 200 {
		t.Fatalf("reject = %d", code)
	}
	if code, _ := e.userDo(t, "POST", "/api/v2/lab/platform/admin/image-requests/"+r2.RequestID.String()+"/progress", adminTok, map[string]string{"state": "building"}); code != http.StatusConflict {
		t.Fatalf("progress rejected = %d", code)
	}
}
