package httpapi_test

import (
	"context"
	"encoding/json"
	"strings"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

func TestR55AdminCPUCreationOptions(t *testing.T) {
	e := newEnv(t)
	admin := uuid.New()
	adminTok := e.login(t, coder.User{ID: admin, Username: "r38c-admin", Status: "active"})
	if err := e.st.BootstrapAdmin(context.Background(), admin, "r38c-admin"); err != nil {
		t.Fatal(err)
	}
	if code, body := e.userDo(t, "POST", "/api/v2/lab/platform/admin/environments", adminTok, map[string]any{
		"environment_id": "cpu-dev", "name": "GPU dev", "series": "cpu-dev", "description": "test"}); code != 201 {
		t.Fatalf("env: %d %s", code, body)
	}
	tpl, tplv := uuid.New(), uuid.New()
	digest := "registry.lab.internal/lab-cpu-dev@sha256:" + strings.Repeat("a", 64)
	body := map[string]any{"version_label": "r38c-r1", "image_ref": digest, "python_version": "3.12", "ide_version": "code-server",
		"build_evidence": "target/build.json", "verification_evidence": "target/start.json",
		"coder_template_id": tpl, "coder_template_version_id": tplv,
		"creation_options": []map[string]any{{"pool": "cpu", "template_slug": "lab-cpu-small",
			"gpu_type_ids": []string{}, "coder_environment_value": "cpu-dev-diagnostics-r26"}}}
	code, raw := e.userDo(t, "POST", "/api/v2/lab/platform/admin/environments/cpu-dev/versions", adminTok, body)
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
	if code, raw := e.userDo(t, "POST", "/api/v2/lab/platform/admin/environments/cpu-dev/versions/"+created.VersionID.String()+"/publish", adminTok, nil); code != 200 {
		t.Fatalf("publish: %d %s", code, raw)
	}
}
