package httpapi_test

import (
	"context"
	"encoding/json"
	"net/http"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

func TestR15KGPUTypeRequestAndApproval(t *testing.T) {
	e := newEnv(t)
	admin, member := uuid.New(), uuid.New()
	adminTok := e.login(t, coder.User{ID: admin, Username: "gpu-admin", Status: "active"})
	memberTok := e.login(t, coder.User{ID: member, Username: "gpu-member", Status: "active"})
	e.userDo(t, "GET", "/api/v2/lab/platform/me", adminTok, nil)
	e.userDo(t, "GET", "/api/v2/lab/platform/me", memberTok, nil)
	if err := e.st.BootstrapAdmin(context.Background(), admin, "gpu-admin"); err != nil {
		t.Fatal(err)
	}
	body := map[string]any{"pool": "gpu-standard", "duration_seconds": 3600, "reason": "gpu test",
		"spec": map[string]any{"cpu_millicores": 2000, "memory_bytes": int64(4 << 30), "gpu_standard": 1, "gpu_type_id": "test-t4-16gb"}}
	code, resp := e.userDo(t, "POST", "/api/v2/lab/platform/requests", memberTok, body)
	if code != http.StatusCreated {
		t.Fatalf("gpu request = %d %s", code, resp)
	}
	var req struct {
		ID uuid.UUID `json:"id"`
	}
	_ = json.Unmarshal(resp, &req)
	approve := map[string]any{"valid_from": e.now.Format(time.RFC3339), "valid_until": e.now.Add(2 * time.Hour).Format(time.RFC3339), "reason": "ok"}
	if code, resp := e.userDo(t, "POST", "/api/v2/lab/platform/admin/requests/"+req.ID.String()+"/approve", adminTok, approve); code != 200 {
		t.Fatalf("approve gpu = %d %s", code, resp)
	}
	var gpuType string
	if err := e.st.Pool().QueryRow(context.Background(), `SELECT gpu_type_id FROM grants WHERE request_id=$1`, req.ID).Scan(&gpuType); err != nil {
		t.Fatal(err)
	}
	if gpuType != "test-t4-16gb" {
		t.Fatalf("grant type = %q", gpuType)
	}
	// A type not in the catalog is rejected.
	unknown := map[string]any{"pool": "gpu-standard", "duration_seconds": 3600, "reason": "bad",
		"spec": map[string]any{"cpu_millicores": 1000, "memory_bytes": int64(1 << 30), "gpu_standard": 1, "gpu_type_id": "rtx-4090-24gb"}}
	if code, _ := e.userDo(t, "POST", "/api/v2/lab/platform/requests", memberTok, unknown); code != http.StatusConflict {
		t.Fatalf("unknown type = %d", code)
	}
	// GPU without a type is not silently accepted.
	missing := map[string]any{"pool": "gpu-standard", "duration_seconds": 3600, "reason": "bad",
		"spec": map[string]any{"cpu_millicores": 1000, "memory_bytes": int64(1 << 30), "gpu_standard": 1}}
	if code, _ := e.userDo(t, "POST", "/api/v2/lab/platform/requests", memberTok, missing); code != http.StatusBadRequest {
		t.Fatalf("missing type = %d", code)
	}
}
