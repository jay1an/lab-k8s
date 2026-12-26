package main

import (
	"context"
	"encoding/json"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/httpapi"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
	"lab.internal/lab-policy/internal/testdb"
)

func rel(t *testing.T, pg *store.PG, envID, name, series string, tpl, ver uuid.UUID, image, envValue string, option model.CreationOption) {
	t.Helper()
	ctx := context.Background()
	if _, err := pg.CreateEnvironment(ctx, envID, name, series, "synthetic", time.Now().UTC()); err != nil && !strings.Contains(err.Error(), "already exists") {
		t.Fatal(err)
	}
	v := model.EnvironmentVersion{VersionID: uuid.New(), EnvironmentID: envID, VersionLabel: "r53-" + uuid.NewString()[:8], Status: "draft",
		ImageRef: image, BuildEvidence: "synthetic-build", VerificationEvidence: "synthetic-start",
		CoderTemplateID: &tpl, CoderTemplateVersionID: &ver, CreationOptions: []model.CreationOption{option}}
	if _, err := pg.CreateEnvironmentVersion(ctx, envID, v, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	if _, err := pg.PublishEnvironmentVersion(ctx, envID, v.VersionID, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	_ = envValue
}

func TestR53CatalogGeneratorHTTPReadbackAndFailureIsolation(t *testing.T) {
	pg := testdb.Open(t)
	if _, err := pg.Pool().Exec(context.Background(), `TRUNCATE environments CASCADE`); err != nil {
		t.Fatal(err)
	}
	ctx := context.Background()
	for _, p := range []model.Pool{{ID: model.PoolCPU, DisplayName: "CPU", Open: true, GPUModel: "none"}, {ID: model.PoolGPUStandard, DisplayName: "GPU", Open: true, GPUModel: "Tesla-T4"}, {ID: model.PoolGPUPremium, DisplayName: "Premium", Open: true, GPUModel: "none"}} {
		if err := pg.EnsurePool(ctx, p); err != nil {
			t.Fatal(err)
		}
	}
	if _, err := pg.Pool().Exec(ctx, `INSERT INTO gpu_types (type_id,vendor,product_name,memory_bytes,nominal_memory_bytes,visible_memory_bytes,tier,whole_card,schedulable,capacity_known,node_selectors_verified,total,available,node_selector,observed_at)
		VALUES ('test-t4-16gb','NVIDIA','Test T4',16106127360,17179869184,16106127360,'standard',true,true,true,true,4,4,'{"lab.example/gpu-model":"Tesla-T4"}'::jsonb,now()) ON CONFLICT (type_id) DO NOTHING`); err != nil {
		t.Fatal(err)
	}
	tplCPU, verCPU, tplGPU, verGPU, tplBad, verBad := uuid.New(), uuid.New(), uuid.New(), uuid.New(), uuid.New(), uuid.New()
	old1, old2 := uuid.New(), uuid.New()
	cpuA, cpuB := strings.Repeat("a", 64), strings.Repeat("b", 64)
	gpuD := strings.Repeat("c", 64)
	suffix := uuid.NewString()[:6]
	rel(t, pg, "cpu-a-"+suffix, "CPU 通用", "cpu-dev", tplCPU, verCPU, "lab.local/cpu-a@sha256:"+cpuA, "cpu-a", model.CreationOption{Pool: model.PoolCPU, TemplateSlug: "lab-cpu-small", GPUTypeIDs: []string{}, CoderEnvironmentValue: "cpu-a"})
	rel(t, pg, "cpu-b-"+suffix, "CPU · VS Code", "cpu-dev", tplCPU, verCPU, "lab.local/cpu-b@sha256:"+cpuB, "cpu-b", model.CreationOption{Pool: model.PoolCPU, TemplateSlug: "lab-cpu-small", GPUTypeIDs: []string{}, CoderEnvironmentValue: "cpu-b"})
	max := 2
	rel(t, pg, "gpu-"+suffix, "GPU · PyTorch", "cuda-dev", tplGPU, verGPU, "lab.local/gpu@sha256:"+gpuD, "gpu-t4", model.CreationOption{Pool: model.PoolGPUStandard, TemplateSlug: "lab-gpu-t4", GPUTypeIDs: []string{"tesla-t4-16gb"}, CoderEnvironmentValue: "gpu-t4", MaxGPUCards: &max})
	// Two stale T4 versions remain published but do not match the active template version.
	rel(t, pg, "gpu-"+suffix, "GPU · PyTorch", "cuda-dev", tplGPU, old1, "lab.local/gpu@sha256:"+gpuD, "gpu-t4", model.CreationOption{Pool: model.PoolGPUStandard, TemplateSlug: "lab-gpu-t4", GPUTypeIDs: []string{"tesla-t4-16gb"}, CoderEnvironmentValue: "gpu-t4", MaxGPUCards: &max})
	rel(t, pg, "gpu-"+suffix, "GPU · PyTorch", "cuda-dev", tplGPU, old2, "lab.local/gpu@sha256:"+gpuD, "gpu-t4", model.CreationOption{Pool: model.PoolGPUStandard, TemplateSlug: "lab-gpu-t4", GPUTypeIDs: []string{"tesla-t4-16gb"}, CoderEnvironmentValue: "gpu-t4", MaxGPUCards: &max})
	// A broken template must not block the healthy CPU/GPU templates.
	rel(t, pg, "bad-"+suffix, "Broken", "cpu-dev", tplBad, verBad, "lab.local/bad@sha256:"+strings.Repeat("d", 64), "bad", model.CreationOption{Pool: model.PoolCPU, TemplateSlug: "lab-bad", GPUTypeIDs: []string{}, CoderEnvironmentValue: "bad"})
	jsonVars := func(m any) string { b, _ := json.Marshal(m); return string(b) }
	fake := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		switch {
		case strings.HasSuffix(r.URL.Path, "/users/me"):
			_ = json.NewEncoder(w).Encode(map[string]any{"id": uuid.New(), "username": "r53-generator", "status": "active"})
		case strings.Contains(r.URL.Path, "/templates/"+tplBad.String()):
			http.Error(w, "template backend failed", http.StatusInternalServerError)
		case strings.HasPrefix(r.URL.Path, "/api/v2/templates/"):
			id := strings.TrimPrefix(r.URL.Path, "/api/v2/templates/")
			out := map[string]any{"id": id, "name": "lab-cpu-small", "active_version_id": verCPU}
			if id == tplGPU.String() {
				out["name"] = "lab-gpu-t4"
				out["active_version_id"] = verGPU
			}
			if id == tplBad.String() {
				http.Error(w, "bad", 500)
				return
			}
			_ = json.NewEncoder(w).Encode(out)
		case strings.HasSuffix(r.URL.Path, "/rich-parameters"):
			ver := strings.Split(r.URL.Path, "/")[4]
			parameter := func(name string, options ...string) map[string]any {
				values := make([]map[string]string, 0, len(options))
				for _, value := range options {
					values = append(values, map[string]string{"name": value, "value": value})
				}
				return map[string]any{"name": name, "type": "string", "options": values}
			}
			params := []map[string]any{parameter("cpu"), parameter("memory"), parameter("host", "auto")}
			if ver == verGPU.String() {
				params = append(params, parameter("gpu_count", "0", "1", "2"), parameter("gpu_type_id", "tesla-t4-16gb"), parameter("environment", "gpu-t4"))
				params[len(params)-1]["default_value"] = "gpu-t4"
			} else {
				params = append(params, parameter("gpu_count", "0"), parameter("environment", "cpu-a", "cpu-b"))
				params[len(params)-1]["default_value"] = "cpu-a"
			}
			_ = json.NewEncoder(w).Encode(params)
		case strings.HasSuffix(r.URL.Path, "/variables"):
			ver := strings.Split(r.URL.Path, "/")[4]
			if ver == verGPU.String() {
				_ = json.NewEncoder(w).Encode([]map[string]any{{"name": "image_catalog", "value": jsonVars(map[string]string{"gpu-t4": "lab.local/gpu@sha256:" + gpuD}), "sensitive": false}, {"name": "default_environment", "value": "gpu-t4", "sensitive": false}, {"name": "environment_jupyterlab", "value": jsonVars(map[string]bool{"gpu-t4": true}), "sensitive": false}})
				return
			}
			_ = json.NewEncoder(w).Encode([]map[string]any{{"name": "image_catalog", "value": jsonVars(map[string]string{"cpu-a": "lab.local/cpu-a@sha256:" + cpuA, "cpu-b": "lab.local/cpu-b@sha256:" + cpuB}), "sensitive": false}, {"name": "default_environment", "value": "cpu-a", "sensitive": false}, {"name": "environment_jupyterlab", "value": jsonVars(map[string]bool{"cpu-a": true, "cpu-b": false}), "sensitive": false}})
		default:
			http.NotFound(w, r)
		}
	}))
	defer fake.Close()
	out := filepath.Join(t.TempDir(), "catalog.json")
	t.Setenv("LAB_POLICY_DATABASE_URL", testdb.DSN(pg))
	t.Setenv("LAB_POLICY_CODER_URL", fake.URL)
	t.Setenv("LAB_POLICY_CODER_TOKEN", "service-token")
	t.Setenv("LAB_WORKSPACE_CATALOG_OUT", out)
	t.Setenv("LAB_WORKSPACE_CATALOG_TTL_HOURS", "24")
	if err := run(); err != nil {
		t.Fatalf("generator: %v", err)
	}
	service := &httpapi.Server{Store: pg, Coder: coder.New(fake.URL, "service-token"), WorkspaceImagesCatalog: out, Logger: slog.New(slog.NewTextHandler(io.Discard, nil)), Now: time.Now}
	server := httptest.NewServer(service.PublicHandler())
	defer server.Close()
	req, _ := http.NewRequest(http.MethodGet, server.URL+"/api/v2/lab/platform/workspace-images", nil)
	req.Header.Set("Coder-Session-Token", "member-session")
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	body, _ := io.ReadAll(resp.Body)
	if resp.StatusCode != 200 {
		t.Fatalf("readback: %d %s", resp.StatusCode, body)
	}
	var got struct {
		Items []struct {
			TemplateSlug string   `json:"template_slug"`
			Environment  string   `json:"environment"`
			Label        string   `json:"label"`
			Pool         string   `json:"pool"`
			Default      bool     `json:"default"`
			Jupyter      bool     `json:"jupyter"`
			GPUTypeIDs   []string `json:"gpu_type_ids"`
			MaxGPUCards  int      `json:"max_gpu_cards"`
		} `json:"items"`
	}
	if err := json.Unmarshal(body, &got); err != nil {
		t.Fatal(err)
	}
	if len(got.Items) != 3 {
		t.Fatalf("generated readback items=%d %s", len(got.Items), body)
	}
	labels := map[string]string{}
	for _, it := range got.Items {
		labels[it.TemplateSlug+"/"+it.Environment] = it.Label
	}
	if labels["lab-cpu-small/cpu-a"] != "CPU 通用" || labels["lab-cpu-small/cpu-b"] != "CPU · VS Code" || labels["lab-gpu-t4/gpu-t4"] != "GPU · PyTorch" {
		t.Fatalf("labels: %v", labels)
	}
	// Failure preservation: with only stale records, refresh must fail and keep the valid file.
	validBytes, _ := os.ReadFile(out)
	if _, err := pg.Pool().Exec(context.Background(), `TRUNCATE environments CASCADE`); err != nil {
		t.Fatal(err)
	}
	rel(t, pg, "gpu-only-old-"+suffix, "GPU old", "cuda-dev", tplGPU, uuid.New(), "lab.local/gpu@sha256:"+gpuD, "gpu-t4", model.CreationOption{Pool: model.PoolGPUStandard, TemplateSlug: "lab-gpu-t4", GPUTypeIDs: []string{"tesla-t4-16gb"}, CoderEnvironmentValue: "gpu-t4", MaxGPUCards: &max})
	if err := run(); err == nil {
		t.Fatal("stale-only refresh replaced catalog")
	}
	after, _ := os.ReadFile(out)
	if string(after) != string(validBytes) {
		t.Fatal("stale-only refresh changed the existing catalog")
	}
}
