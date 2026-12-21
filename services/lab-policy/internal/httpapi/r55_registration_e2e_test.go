package httpapi_test

import (
	"context"
	"encoding/json"
	"net/http"
	"strings"
	"testing"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
)

func TestR55AdminHTTPCPUAndT4WorkspaceImagesEndToEnd(t *testing.T) {
	e := newEnv(t)
	admin := uuid.New()
	adminTok := e.login(t, coder.User{ID: admin, Username: "r55-admin", Status: "active"})
	if err := e.st.BootstrapAdmin(context.Background(), admin, "r55-admin"); err != nil {
		t.Fatal(err)
	}
	member := uuid.New()
	memberTok := e.login(t, coder.User{ID: member, Username: "r55-member", Status: "active"})
	suffix := uuid.NewString()[:6]
	idCPU := "cpu-" + suffix
	idVS := "vscode-" + suffix
	idGPU := "gpu-" + suffix
	cpuDigestA := strings.Repeat("a", 64)
	cpuDigestB := strings.Repeat("b", 64)
	gpuDigest := "c6520313a2c23698f88cc0d69fde6c1b35f1a9eb65bfb475729b69b633420fed"
	e.srv.ApprovedOfflineImages = append(e.srv.ApprovedOfflineImages,
		"lab.local/cpu-diag@sha256:"+cpuDigestA, "lab.local/cpu-vscode@sha256:"+cpuDigestB)
	tplCPU, verCPU, tplGPU, verGPU := uuid.New(), uuid.New(), uuid.New(), uuid.New()
	e.coder.templates[verCPU] = coder.TemplateVersion{ID: verCPU, TemplateID: tplCPU}
	e.coder.templates[verGPU] = coder.TemplateVersion{ID: verGPU, TemplateID: tplGPU}
	e.coder.templateCatalog[tplCPU] = coder.Template{ID: tplCPU, Name: "lab-cpu-small", ActiveVersionID: verCPU}
	e.coder.templateCatalog[tplGPU] = coder.Template{ID: tplGPU, Name: "lab-gpu-t4", ActiveVersionID: verGPU}
	e.coder.richParams[verCPU] = []coder.RichParameter{{Name: "environment", Type: "string", DefaultValue: "cpu-dev-diagnostics-r26",
		Options: []string{"cpu-dev-diagnostics-r26", "cpu-vscode-web-v4-145-2"}}}
	e.coder.richParams[verGPU] = []coder.RichParameter{{Name: "environment", Type: "string", DefaultValue: "gpu-t4-pytorch-r33",
		Options: []string{"gpu-t4-pytorch-r33"}}}
	for _, env := range []struct{ id, name, series string }{
		{idCPU, "CPU 通用", "cpu-dev"}, {idVS, "CPU · VS Code", "cpu-dev"}, {idGPU, "GPU · PyTorch", "cuda-dev"},
	} {
		code, body := e.userDo(t, http.MethodPost, "/api/v2/lab/platform/admin/environments", adminTok, map[string]any{"environment_id": env.id, "name": env.name, "series": env.series, "description": "r55 e2e"})
		if code != http.StatusCreated {
			t.Fatalf("create env %s: %d %s", env.id, code, body)
		}
	}
	register := func(token, envID, label, image string, tpl, tplv uuid.UUID, opts []map[string]any) (int, []byte, uuid.UUID) {
		body := map[string]any{"version_label": label, "image_ref": image, "python_version": "3.12", "ide_version": "code-server",
			"build_evidence": "synthetic-build", "verification_evidence": "synthetic-start", "coder_template_id": tpl, "coder_template_version_id": tplv, "creation_options": opts}
		code, raw := e.userDo(t, http.MethodPost, "/api/v2/lab/platform/admin/environments/"+envID+"/versions", token, body)
		var created struct {
			VersionID uuid.UUID `json:"version_id"`
		}
		_ = json.Unmarshal(raw, &created)
		return code, raw, created.VersionID
	}
	publish := func(token, envID string, vid uuid.UUID) (int, []byte) {
		return e.userDo(t, http.MethodPost, "/api/v2/lab/platform/admin/environments/"+envID+"/versions/"+vid.String()+"/publish", token, nil)
	}
	cpuOpt := func(envValue string) map[string]any {
		return map[string]any{"pool": "cpu", "template_slug": "lab-cpu-small", "gpu_type_ids": []string{}, "coder_environment_value": envValue}
	}
	for _, tc := range []struct{ envID, label, envValue, image string }{
		{idCPU, "cpu-a-r55", "cpu-dev-diagnostics-r26", "lab.local/cpu-diag@sha256:" + cpuDigestA},
		{idVS, "cpu-b-r55", "cpu-vscode-web-v4-145-2", "lab.local/cpu-vscode@sha256:" + cpuDigestB},
	} {
		code, raw, vid := register(adminTok, tc.envID, tc.label, tc.image, tplCPU, verCPU, []map[string]any{cpuOpt(tc.envValue)})
		if code != http.StatusCreated {
			t.Fatalf("CPU version %s: %d %s", tc.envID, code, raw)
		}
		if code, raw = publish(adminTok, tc.envID, vid); code != http.StatusOK {
			t.Fatalf("CPU publish %s: %d %s", tc.envID, code, raw)
		}
	}
	code, raw, gpuVID := register(adminTok, idGPU, "gpu-r55", "lab.local/gpu-dev@sha256:"+gpuDigest, tplGPU, verGPU,
		[]map[string]any{{"pool": "gpu-standard", "template_slug": "lab-gpu-t4", "gpu_type_ids": []string{"test-t4-16gb"}, "coder_environment_value": "gpu-t4-pytorch-r33", "max_gpu_cards": 2}})
	if code != http.StatusCreated {
		t.Fatalf("GPU version: %d %s", code, raw)
	}
	if code, raw = publish(adminTok, idGPU, gpuVID); code != http.StatusOK {
		t.Fatalf("GPU publish: %d %s", code, raw)
	}

	code, raw, images := readWorkspaceImages(t, e, memberTok)
	if code != http.StatusOK {
		t.Fatalf("workspace-images: %d %s", code, raw)
	}
	if len(images.Items) != 3 {
		t.Fatalf("expected 3 items: %s", raw)
	}
	for _, it := range images.Items {
		if it.TemplateVersionID != verCPU.String() && it.TemplateVersionID != verGPU.String() {
			t.Fatalf("wrong template version: %+v", it)
		}
		if it.Pool == "cpu" && (len(it.GPUTypeIDs) != 0 || it.MaxGPUCards != 0) {
			t.Fatalf("CPU item mixed GPU: %+v", it)
		}
		if it.Pool == "gpu-standard" && (len(it.GPUTypeIDs) != 1 || it.GPUTypeIDs[0] != "test-t4-16gb" || it.MaxGPUCards != 2) {
			t.Fatalf("T4 model/card lost: %+v", it)
		}
	}
	// Old catalog read: CPU options stay CPU and do not offer GPU selection.
	code, raw = e.userDo(t, http.MethodGet, "/api/v2/lab/platform/environments", memberTok, nil)
	if code != http.StatusOK {
		t.Fatalf("environments: %d %s", code, raw)
	}
	var old struct {
		Items []struct {
			EnvironmentID string `json:"environment_id"`
			Versions      []struct {
				CreationOptions []struct {
					Pool       string   `json:"pool"`
					GPUTypeIDs []string `json:"gpu_type_ids"`
				} `json:"creation_options"`
			} `json:"versions"`
		} `json:"items"`
	}
	if err := json.Unmarshal(raw, &old); err != nil {
		t.Fatal(err)
	}
	for _, env := range old.Items {
		if env.EnvironmentID != idCPU && env.EnvironmentID != idVS {
			continue
		}
		for _, v := range env.Versions {
			for _, o := range v.CreationOptions {
				if o.Pool != "cpu" || len(o.GPUTypeIDs) != 0 {
					t.Fatalf("old CPU catalog mixed GPU: %s", raw)
				}
			}
		}
	}
	// CPU with a GPU type, non-zero max, or an unknown pool is rejected at registration.
	cases := []struct {
		name string
		opts []map[string]any
	}{
		{"cpu-gpu", []map[string]any{{"pool": "cpu", "template_slug": "lab-cpu-small", "gpu_type_ids": []string{"test-t4-16gb"}, "coder_environment_value": "cpu-dev-diagnostics-r26"}}},
		{"cpu-cards", []map[string]any{{"pool": "cpu", "template_slug": "lab-cpu-small", "gpu_type_ids": []string{}, "coder_environment_value": "cpu-dev-diagnostics-r26", "max_gpu_cards": 1}}},
		{"unknown-pool", []map[string]any{{"pool": "gpu-unknown", "template_slug": "lab-cpu-small", "gpu_type_ids": []string{}, "coder_environment_value": "cpu-dev-diagnostics-r26"}}},
	}
	for _, tc := range cases {
		code, raw, _ := register(adminTok, idCPU, "bad-"+tc.name+"-"+suffix, "lab.local/cpu-diag@sha256:"+cpuDigestA, tplCPU, verCPU, tc.opts)
		if code != http.StatusBadRequest {
			t.Fatalf("%s accepted: %d %s", tc.name, code, raw)
		}
	}
	// Unreviewed digest is rejected at publish.
	code, raw, unaudited := register(adminTok, idCPU, "unaudited-"+suffix, "lab.local/unaudited@sha256:"+strings.Repeat("d", 64), tplCPU, verCPU, []map[string]any{cpuOpt("cpu-dev-diagnostics-r26")})
	if code != http.StatusCreated {
		t.Fatalf("unaudited register: %d %s", code, raw)
	}
	if code, raw = publish(adminTok, idCPU, unaudited); code != http.StatusConflict {
		t.Fatalf("unaudited publish accepted: %d %s", code, raw)
	}
	// A member cannot register a version.
	if code, _ := e.userDo(t, http.MethodPost, "/api/v2/lab/platform/admin/environments/"+idCPU+"/versions", memberTok, map[string]any{"version_label": "member-" + suffix, "image_ref": "lab.local/cpu-diag@sha256:" + cpuDigestA}); code != http.StatusForbidden {
		t.Fatalf("member registration: %d", code)
	}
}
