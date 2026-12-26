package httpapi_test

import (
	"context"
	"encoding/json"
	"net/http"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

func TestTrainingApprovalIsOneRunAndNeverWorkspaceAccess(t *testing.T) {
	e := newEnv(t)
	admin, member := uuid.New(), uuid.New()
	manager := e.login(t, coder.User{ID: admin, Username: "training-manager", Status: "active"})
	student := e.login(t, coder.User{ID: member, Username: "training-student", Status: "active"})
	ctx := context.Background()
	if err := e.st.BootstrapAdmin(ctx, admin, "training-manager"); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.EnsureSubject(ctx, member, "training-student", ""); err != nil {
		t.Fatal(err)
	}
	readyHome(t, e.st, member)
	const base = "/api/v2/lab/platform"
	input := map[string]any{"pool": "gpu-standard", "gpu_tier": "standard", "gpu_scope": "training", "gpu_count": 2,
		"duration_seconds": 7500, "reason": "parallel run"}
	if status, _ := e.userDo(t, "POST", base+"/requests", student, input); status != http.StatusNotFound {
		t.Fatalf("disabled account: %d", status)
	}
	e.srv.TrainingOwners = map[uuid.UUID]bool{member: true}
	status, raw := e.userDo(t, "POST", base+"/requests", student, input)
	var req struct {
		ID    uuid.UUID
		Scope string `json:"gpu_scope"`
	}
	if status != 201 || json.Unmarshal(raw, &req) != nil || req.ID == uuid.Nil || req.Scope != "training" {
		t.Fatalf("request: %d %s", status, raw)
	}
	url := base + "/admin/requests/" + req.ID.String() + "/approve"
	review := map[string]any{"gpu_count": 2, "valid_from": e.now.Format(time.RFC3339),
		"valid_until": e.now.Add(24 * time.Hour).Format(time.RFC3339), "reason": "confirmed"}
	if status, _ = e.userDo(t, "POST", url, manager, review); status != 400 {
		t.Fatalf("missing runtime: %d", status)
	}
	review["run_seconds"] = 7500
	status, raw = e.userDo(t, "POST", url, manager, review)
	if status != 200 || !strings.Contains(string(raw), `"run_seconds":7500`) || !strings.Contains(string(raw), `"max_uses":1`) {
		t.Fatalf("approval: %d %s", status, raw)
	}
	status, raw = e.userDo(t, "GET", base+"/me", student, nil)
	if status != 200 || !strings.Contains(string(raw), `"gpu_scope":"training"`) || !strings.Contains(string(raw), `"run_seconds":7500`) {
		t.Fatalf("me: %d %s", status, raw)
	}
	status, raw = e.userDo(t, "GET", base+"/me/gpu-authorizations", student, nil)
	if status != 200 || strings.Contains(string(raw), `"gpu_scope":"training"`) || strings.Contains(string(raw), `"remaining_cards":2`) {
		t.Fatalf("workspace access: %d %s", status, raw)
	}
}
