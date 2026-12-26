package httpapi_test

import (
	"context"
	"encoding/json"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
)

type imageFixture struct {
	envVersion model.EnvironmentVersion
	envID      string
	tplID      uuid.UUID
	tplVersion uuid.UUID
	digest     string
}

func seedImageVersion(t *testing.T, e *env, envID, name, series string, tplID, tplVersion uuid.UUID, digest string, option model.CreationOption) imageFixture {
	t.Helper()
	ctx := context.Background()
	if _, err := e.st.CreateEnvironment(ctx, envID, name, series, "synthetic", e.now); err != nil && !strings.Contains(err.Error(), "already exists") {
		t.Fatal(err)
	}
	v := model.EnvironmentVersion{VersionID: uuid.New(), EnvironmentID: envID, VersionLabel: "r53-" + uuid.NewString()[:8], Status: "draft",
		ImageRef: "lab.local/workspace@sha256:" + digest, BuildEvidence: "synthetic-build", VerificationEvidence: "synthetic-start",
		CoderTemplateID: &tplID, CoderTemplateVersionID: &tplVersion, CreationOptions: []model.CreationOption{option}}
	if _, err := e.st.CreateEnvironmentVersion(ctx, envID, v, e.now); err != nil {
		t.Fatal(err)
	}
	pub, err := e.st.PublishEnvironmentVersion(ctx, envID, v.VersionID, e.now)
	if err != nil {
		t.Fatal(err)
	}
	return imageFixture{envVersion: *pub, envID: envID, tplID: tplID, tplVersion: tplVersion, digest: digest}
}

func imageParameters(gpu bool) []coder.RichParameter {
	base := []coder.RichParameter{
		{Name: "cpu", Type: "string"}, {Name: "memory", Type: "string"},
		{Name: "host", Type: "string", Options: []string{"auto", "lab-test-01"}},
		{Name: "gpu_count", Type: "string", Options: []string{"0"}},
	}
	if gpu {
		base[3].Options = []string{"0", "1", "2"}
		return append(base,
			coder.RichParameter{Name: "gpu_type_id", Type: "string", Options: []string{"tesla-t4-16gb"}},
			coder.RichParameter{Name: "environment", Type: "string", DefaultValue: "gpu-t4-pytorch-r33", Options: []string{"gpu-t4-pytorch-r33"}})
	}
	return append(base, coder.RichParameter{Name: "environment", Type: "string", DefaultValue: "cpu-dev-diagnostics-r26", Options: []string{"cpu-dev-diagnostics-r26", "cpu-vscode-web-v4-145-2"}})
}

func imageEnv(t *testing.T) (*env, imageFixture, imageFixture, imageFixture, uuid.UUID, uuid.UUID) {
	t.Helper()
	e := newEnv(t)
	tplCPU, verCPU, tplGPU, verGPU := uuid.New(), uuid.New(), uuid.New(), uuid.New()
	cpuDigest := strings.Repeat("a", 64)
	gpuDigest := strings.Repeat("b", 64)
	e.coder.templateCatalog[tplCPU] = coder.Template{ID: tplCPU, Name: "lab-cpu-small", ActiveVersionID: verCPU}
	e.coder.templates[verCPU] = coder.TemplateVersion{ID: verCPU, TemplateID: tplCPU}
	e.coder.richParams[verCPU] = imageParameters(false)
	e.coder.templateCatalog[tplGPU] = coder.Template{ID: tplGPU, Name: "lab-gpu-t4", ActiveVersionID: verGPU}
	e.coder.templates[verGPU] = coder.TemplateVersion{ID: verGPU, TemplateID: tplGPU}
	e.coder.richParams[verGPU] = imageParameters(true)
	suffix := uuid.NewString()[:6]
	cpuID, vsID, gpuID := "cpu-"+suffix, "vscode-"+suffix, "gpu-"+suffix
	cpu := seedImageVersion(t, e, cpuID, "CPU 通用", "cpu-dev", tplCPU, verCPU, cpuDigest,
		model.CreationOption{Pool: model.PoolCPU, TemplateSlug: "lab-cpu-small", GPUTypeIDs: []string{}, CoderEnvironmentValue: "cpu-dev-diagnostics-r26"})
	vs := seedImageVersion(t, e, vsID, "CPU · VS Code", "cpu-dev", tplCPU, verCPU, cpuDigest,
		model.CreationOption{Pool: model.PoolCPU, TemplateSlug: "lab-cpu-small", GPUTypeIDs: []string{}, CoderEnvironmentValue: "cpu-vscode-web-v4-145-2"})
	max := 2
	gpu := seedImageVersion(t, e, gpuID, "GPU · PyTorch", "cuda-dev", tplGPU, verGPU, gpuDigest,
		model.CreationOption{Pool: model.PoolGPUStandard, TemplateSlug: "lab-gpu-t4", GPUTypeIDs: []string{"tesla-t4-16gb"}, CoderEnvironmentValue: "gpu-t4-pytorch-r33", MaxGPUCards: &max})
	// A historical duplicate option must collapse to one item and keep the legal multi-card limit.
	olderMax := 1
	_ = seedImageVersion(t, e, gpuID, "GPU · PyTorch", "cuda-dev", tplGPU, verGPU, gpuDigest,
		model.CreationOption{Pool: model.PoolGPUStandard, TemplateSlug: "lab-gpu-t4", GPUTypeIDs: []string{"tesla-t4-16gb"}, CoderEnvironmentValue: "gpu-t4-pytorch-r33", MaxGPUCards: &olderMax})
	return e, cpu, vs, gpu, tplCPU, tplGPU
}

type imagesResponse struct {
	Items []struct {
		TemplateSlug      string   `json:"template_slug"`
		TemplateVersionID string   `json:"template_version_id"`
		Environment       string   `json:"environment"`
		Label             string   `json:"label"`
		Pool              string   `json:"pool"`
		Default           bool     `json:"default"`
		Jupyter           bool     `json:"jupyter"`
		GPUTypeIDs        []string `json:"gpu_type_ids"`
		MaxGPUCards       int      `json:"max_gpu_cards"`
	} `json:"items"`
}

func readWorkspaceImages(t *testing.T, e *env, token string) (int, []byte, imagesResponse) {
	t.Helper()
	code, raw := e.userDo(t, http.MethodGet, "/api/v2/lab/platform/workspace-images", token, nil)
	var out imagesResponse
	if code == http.StatusOK {
		if err := json.Unmarshal(raw, &out); err != nil {
			t.Fatal(err)
		}
	}
	return code, raw, out
}

func TestR53WorkspaceImagesAuthAndTrustedFallback(t *testing.T) {
	e, cpu, vs, gpu, _, _ := imageEnv(t)
	// Anonymous access is refused by the existing session middleware.
	if code, _, _ := readWorkspaceImages(t, e, ""); code != http.StatusUnauthorized {
		t.Fatalf("anonymous: %d", code)
	}
	member := e.login(t, coder.User{ID: uuid.New(), Username: "r53-member", Status: "active"})
	code, raw, out := readWorkspaceImages(t, e, member)
	if code != http.StatusOK || len(out.Items) != 3 {
		t.Fatalf("fallback catalog: %d %s", code, raw)
	}
	by := map[string]int{}
	for i, it := range out.Items {
		by[it.TemplateSlug+"/"+it.Environment] = i
	}
	for key := range map[string]bool{"lab-cpu-small/cpu-dev-diagnostics-r26": true, "lab-cpu-small/cpu-vscode-web-v4-145-2": true, "lab-gpu-t4/gpu-t4-pytorch-r33": true} {
		if _, ok := by[key]; !ok {
			t.Fatalf("missing %s: %s", key, raw)
		}
	}
	for _, it := range out.Items {
		if it.TemplateVersionID == "" || it.Label == "" || it.Pool == "" {
			t.Fatalf("incomplete item: %+v", it)
		}
		if it.Pool == "cpu" && (len(it.GPUTypeIDs) != 0 || it.MaxGPUCards != 0) {
			t.Fatalf("CPU item has GPU fields: %+v", it)
		}
		if it.Pool == "gpu-standard" && (len(it.GPUTypeIDs) != 1 || it.MaxGPUCards != 2) {
			t.Fatalf("GPU item limits lost: %+v", it)
		}
	}
	// A closed pool hides only its own items; CPU still works.
	if _, err := e.st.Pool().Exec(context.Background(), `UPDATE resource_pools SET open=false WHERE id='gpu-standard'`); err != nil {
		t.Fatal(err)
	}
	code, raw, out = readWorkspaceImages(t, e, member)
	if code != http.StatusOK || len(out.Items) != 2 {
		t.Fatalf("closed pool: %d %s", code, raw)
	}
	for _, it := range out.Items {
		if it.Pool != "cpu" {
			t.Fatalf("closed GPU pool item returned: %s", raw)
		}
	}
	// Wrong type/pool is rejected; GPU failure must not hide CPU.
	if _, err := e.st.Pool().Exec(context.Background(), `UPDATE resource_pools SET open=true WHERE id='gpu-standard'`); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(context.Background(), `UPDATE environment_versions SET creation_options='[{"pool":"gpu-premium","template_slug":"lab-gpu-t4","gpu_type_ids":["tesla-t4-16gb"],"coder_environment_value":"gpu-t4-pytorch-r33","max_gpu_cards":2}]' WHERE environment_id=$1`, gpu.envID); err != nil {
		t.Fatal(err)
	}
	code, raw, out = readWorkspaceImages(t, e, member)
	if code != http.StatusOK || len(out.Items) != 2 {
		t.Fatalf("mismatched tier accepted: %d %s", code, raw)
	}
	_ = cpu
	_ = vs
}

func TestR53WorkspaceImagesFileValidationJupyterDuplicateAndExpiry(t *testing.T) {
	e, cpu, vs, gpu, tplCPU, _ := imageEnv(t)
	member := e.login(t, coder.User{ID: uuid.New(), Username: "r53-file", Status: "active"})
	path := filepath.Join(t.TempDir(), "workspace-images.json")
	write := func(v any) {
		raw, _ := json.Marshal(v)
		if err := os.WriteFile(path, raw, 0o600); err != nil {
			t.Fatal(err)
		}
	}
	future := e.now.Add(time.Hour).Format(time.RFC3339)
	entry := func(f imageFixture, label string, jupyter bool, def bool) map[string]any {
		envValue := "cpu-dev-diagnostics-r26"
		if label == "CPU · VS Code" {
			envValue = "cpu-vscode-web-v4-145-2"
		}
		if strings.Contains(label, "GPU") {
			envValue = "gpu-t4-pytorch-r33"
		}
		return map[string]any{"environment": envValue,
			"label": label, "default": def, "jupyter": jupyter, "image_digest": "sha256:" + f.digest, "environment_version_id": f.envVersion.VersionID.String()}
	}
	write(map[string]any{"version": 1, "generated_at": e.now.Format(time.RFC3339), "expires_at": future,
		"templates": []map[string]any{
			{"template_slug": "lab-cpu-small", "template_id": tplCPU, "template_version_id": cpu.tplVersion, "environments": []any{
				entry(cpu, "CPU 通用", true, true), entry(vs, "CPU · VS Code", false, false),
				// Duplicate key with a conflicting label must be rejected as untrusted.
				map[string]any{"environment": "cpu-dev-diagnostics-r26", "label": "CONFLICT", "jupyter": true, "default": true, "image_digest": "sha256:" + cpu.digest, "environment_version_id": cpu.envVersion.VersionID.String()},
			}},
			{"template_slug": "lab-gpu-t4", "template_id": gpu.tplID, "template_version_id": gpu.tplVersion, "environments": []any{
				entry(gpu, "GPU · PyTorch", true, true),
			}},
		}})
	e.srv.WorkspaceImagesCatalog = path
	code, raw, out := readWorkspaceImages(t, e, member)
	if code != http.StatusOK || len(out.Items) != 2 {
		t.Fatalf("file catalog: %d %s", code, raw)
	}
	for _, it := range out.Items {
		if it.Environment == "cpu-dev-diagnostics-r26" && (!it.Jupyter || !it.Default || it.Label != "CPU 通用") {
			t.Fatalf("CPU jupyter/default: %s", raw)
		}
		if it.Environment == "cpu-vscode-web-v4-145-2" && (it.Jupyter || it.Default || it.Label != "CPU · VS Code") {
			t.Fatalf("VS item: %s", raw)
		}
		if it.Environment == "gpu-t4-pytorch-r33" && (!it.Jupyter || it.Pool != "gpu-standard" || it.MaxGPUCards != 2) {
			t.Fatalf("GPU item: %s", raw)
		}
	}
	// Unlike fallback, the pinned file identifies one exact record. Never
	// substitute a different publication if that record exceeds the template.
	e.coder.richParams[gpu.tplVersion][3].Options = []string{"0", "1"}
	if code, raw, out := readWorkspaceImages(t, e, member); code != 200 || len(out.Items) != 1 || out.Items[0].Pool != "cpu" {
		t.Fatalf("pinned two-card publication drift: %d %s", code, raw)
	}
	e.coder.richParams[gpu.tplVersion] = imageParameters(true)
	// Expired catalog must not be served as trusted input.
	write(map[string]any{"version": 1, "expires_at": e.now.Add(-time.Minute).Format(time.RFC3339), "templates": []any{}})
	if code, raw, _ := readWorkspaceImages(t, e, member); code != http.StatusServiceUnavailable {
		t.Fatalf("expired catalog: %d %s", code, raw)
	}
	// GPU Coder permission failure is isolated; CPU remains available.
	write(map[string]any{"version": 1, "expires_at": future, "templates": []map[string]any{
		{"template_slug": "lab-cpu-small", "template_id": tplCPU, "template_version_id": cpu.tplVersion, "environments": []any{entry(cpu, "CPU 通用", true, true)}},
		{"template_slug": "lab-gpu-t4", "template_id": gpu.tplID, "template_version_id": gpu.tplVersion, "environments": []any{entry(gpu, "GPU · PyTorch", true, true)}},
	}})
	e.coder.templateErrors[tplCPU] = coder.ErrUnauthorized
	e.coder.templateErrors[gpu.tplID] = coder.ErrUnauthorized
	if code, raw, _ := readWorkspaceImages(t, e, member); code != http.StatusServiceUnavailable {
		t.Fatalf("all Coder templates restricted: %d %s", code, raw)
	}
	delete(e.coder.templateErrors, tplCPU)
	code, raw, out = readWorkspaceImages(t, e, member)
	if code != http.StatusOK || len(out.Items) != 1 || out.Items[0].Pool != "cpu" {
		t.Fatalf("CPU dependency on GPU: %d %s", code, raw)
	}
}

func TestR53WorkspaceImagesFallbackAllTemplatesUnavailable(t *testing.T) {
	e, _, _, _, cpu, gpu := imageEnv(t)
	member := e.login(t, coder.User{ID: uuid.New(), Username: "r53-timeout", Status: "active"})
	e.coder.templateErrors[cpu] = os.ErrDeadlineExceeded
	e.coder.templateErrors[gpu] = os.ErrDeadlineExceeded
	code, raw, _ := readWorkspaceImages(t, e, member)
	if code != http.StatusServiceUnavailable {
		t.Fatalf("all template reads timed out, expected 503; got %d %s", code, raw)
	}
}

func TestWorkspaceHardwareDriftKeepsCPUAvailable(t *testing.T) {
	e, _, _, gpu, _, template := imageEnv(t)
	session := e.login(t, coder.User{ID: uuid.New(), Username: "hardware-reader", Status: "active"})
	for label, change := range map[string]func([]coder.RichParameter) []coder.RichParameter{
		"missing count": func(params []coder.RichParameter) []coder.RichParameter { return append(params[:3], params[4:]...) },
		"wrong type": func(params []coder.RichParameter) []coder.RichParameter {
			params[4].Options = []string{"another-type"}
			return params
		},
		"missing automatic host": func(params []coder.RichParameter) []coder.RichParameter {
			params[2].Options = []string{"test-only"}
			return params
		},
		"gap in count": func(params []coder.RichParameter) []coder.RichParameter {
			params[3].Options = []string{"0", "2"}
			return params
		},
		"duplicate count parameter": func(params []coder.RichParameter) []coder.RichParameter { return append(params, params[3]) },
	} {
		t.Run(label, func(t *testing.T) {
			e.coder.richParams[gpu.tplVersion] = change(imageParameters(true))
			code, raw, out := readWorkspaceImages(t, e, session)
			if code != 200 || len(out.Items) != 2 {
				t.Fatalf("expected two CPU entries: %d %s", code, raw)
			}
			for _, item := range out.Items {
				if item.Pool != "cpu" {
					t.Fatalf("unverified GPU choice: %s", raw)
				}
			}
		})
	}
	// A newer two-card mapping and an older single-card mapping coexist.
	// Only the still supported single-card option may survive.
	params := imageParameters(true)
	params[3].Options = []string{"0", "1"}
	e.coder.richParams[gpu.tplVersion] = params
	code, raw, out := readWorkspaceImages(t, e, session)
	if code != 200 || len(out.Items) != 3 {
		t.Fatalf("supported option lost: %d %s", code, raw)
	}
	for _, item := range out.Items {
		if item.Pool == "gpu-standard" && item.MaxGPUCards != 1 {
			t.Fatalf("overstated hardware: %s", raw)
		}
	}
	e.coder.templateCatalog[template] = coder.Template{ID: uuid.New(), Name: "lab-gpu-t4", ActiveVersionID: gpu.tplVersion}
	if code, raw, out := readWorkspaceImages(t, e, session); code != 200 || len(out.Items) != 2 {
		t.Fatalf("wrong template ID: %d %s", code, raw)
	}
}
