package httpapi_test

import (
	"context"
	"encoding/json"
	"strings"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

func TestR38AdminCreationOptionsPersistPublishRevoke(t *testing.T) {
	e := newEnv(t)
	admin, member := uuid.New(), uuid.New()
	adminTok := e.login(t, coder.User{ID: admin, Username: "r38c-admin", Status: "active"})
	memberTok := e.login(t, coder.User{ID: member, Username: "r38c-member", Status: "active"})
	if err := e.st.BootstrapAdmin(context.Background(), admin, "r38c-admin"); err != nil {
		t.Fatal(err)
	}
	if code, body := e.userDo(t, "POST", "/api/v2/lab/platform/admin/environments", adminTok, map[string]any{
		"environment_id": "gpu-dev", "name": "GPU dev", "series": "cuda-dev", "description": "test"}); code != 201 {
		t.Fatalf("env: %d %s", code, body)
	}
	tpl, tplv := uuid.New(), uuid.New()
	digest := "registry.lab.internal/lab-gpu-dev@sha256:" + strings.Repeat("a", 64)
	body := map[string]any{"version_label": "r38c-r1", "image_ref": digest, "python_version": "3.12", "ide_version": "code-server",
		"build_evidence": "target/build.json", "verification_evidence": "target/start.json",
		"coder_template_id": tpl, "coder_template_version_id": tplv,
		"creation_options": []map[string]any{{"pool": "gpu-standard", "template_slug": "lab-gpu-t4",
			"gpu_type_ids": []string{"tesla-t4-16gb"}, "coder_environment_value": "gpu-t4-pytorch-r33"}}}
	code, raw := e.userDo(t, "POST", "/api/v2/lab/platform/admin/environments/gpu-dev/versions", adminTok, body)
	if code != 201 {
		t.Fatalf("version: %d %s", code, raw)
	}
	var created struct {
		VersionID uuid.UUID `json:"version_id"`
	}
	if err := json.Unmarshal(raw, &created); err != nil {
		t.Fatal(err)
	}
	e.coder.templates[tplv] = coder.TemplateVersion{ID: tplv, TemplateID: tpl}
	if code, raw := e.userDo(t, "POST", "/api/v2/lab/platform/admin/environments/gpu-dev/versions/"+created.VersionID.String()+"/publish", adminTok, nil); code != 200 {
		t.Fatalf("publish: %d %s", code, raw)
	}
	code, raw = e.userDo(t, "GET", "/api/v2/lab/platform/environments/gpu-dev", memberTok, nil)
	if code != 200 {
		t.Fatalf("catalog: %d %s", code, raw)
	}
	for _, key := range []string{"creation_options", "lab-gpu-t4", "tesla-t4-16gb", "gpu-t4-pytorch-r33", "max_gpu_cards"} {
		if !strings.Contains(string(raw), key) {
			t.Fatalf("missing %s in %s", key, raw)
		}
	}
	if !strings.Contains(string(raw), `"max_gpu_cards":1`) {
		t.Fatalf("legacy single-card environment detail: %s", raw)
	}
	code, raw = e.userDo(t, "GET", "/api/v2/lab/platform/environments", memberTok, nil)
	if code != 200 || !strings.Contains(string(raw), `"max_gpu_cards":1`) {
		t.Fatalf("legacy single-card environment catalog: %d %s", code, raw)
	}
	if code, _ := e.userDo(t, "POST", "/api/v2/lab/platform/admin/environments/gpu-dev/versions/"+created.VersionID.String()+"/status", adminTok, map[string]any{"status": "revoked", "reason": "r38c test"}); code != 200 {
		t.Fatalf("revoke: %d", code)
	}
	code, raw = e.userDo(t, "GET", "/api/v2/lab/platform/environments/gpu-dev", memberTok, nil)
	if code != 200 || strings.Contains(string(raw), "gpu-t4-pytorch-r33") {
		t.Fatalf("revoked option still visible: %d %s", code, raw)
	}
}

func TestR38OfflinePublishRejectsUnregisteredAndFloating(t *testing.T) {
	e := newEnv(t)
	admin := uuid.New()
	adminTok := e.login(t, coder.User{ID: admin, Username: "r38e-admin", Status: "active"})
	if err := e.st.BootstrapAdmin(context.Background(), admin, "r38e-admin"); err != nil {
		t.Fatal(err)
	}
	if code, body := e.userDo(t, "POST", "/api/v2/lab/platform/admin/environments", adminTok, map[string]any{
		"environment_id": "gpu-e", "name": "GPU", "series": "cuda-dev", "description": "test"}); code != 201 {
		t.Fatalf("env: %d %s", code, body)
	}
	tpl, tplv := uuid.New(), uuid.New()
	base := map[string]any{"version_label": "r38e-r1", "image_ref": "lab.local/gpu-dev@sha256:" + strings.Repeat("b", 64),
		"build_evidence": "target/build.json", "verification_evidence": "target/start.json",
		"coder_template_id": tpl, "coder_template_version_id": tplv,
		"creation_options": []map[string]any{{"pool": "gpu-standard", "template_slug": "lab-gpu-t4",
			"gpu_type_ids": []string{"tesla-t4-16gb"}, "coder_environment_value": "gpu-t4-pytorch-r33"}}}
	code, raw := e.userDo(t, "POST", "/api/v2/lab/platform/admin/environments/gpu-e/versions", adminTok, base)
	if code != 201 {
		t.Fatalf("version: %d %s", code, raw)
	}
	var v struct {
		VersionID uuid.UUID `json:"version_id"`
	}
	_ = json.Unmarshal(raw, &v)
	e.coder.templates[tplv] = coder.TemplateVersion{ID: tplv, TemplateID: tpl}
	if code, _ := e.userDo(t, "POST", "/api/v2/lab/platform/admin/environments/gpu-e/versions/"+v.VersionID.String()+"/publish", adminTok, nil); code != 409 {
		t.Fatalf("unregistered offline publish = %d, want 409", code)
	}
	floating := map[string]any{"version_label": "r38e-r2", "image_ref": "lab.local/gpu-dev:latest"}
	if code, _ := e.userDo(t, "POST", "/api/v2/lab/platform/admin/environments/gpu-e/versions", adminTok, floating); code != 400 {
		t.Fatalf("floating image = %d, want 400", code)
	}
}
