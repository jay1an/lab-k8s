package httpapi_test

import (
	"context"
	"encoding/json"
	"net/http"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
)

func TestRequestDetailIncludesPublicApprovalDecision(t *testing.T) {
	e := newEnv(t)
	u, admin := uuid.New(), uuid.New()
	session := e.login(t, coder.User{ID: u, Username: "member", Status: "active"})
	adminSession := e.login(t, coder.User{ID: admin, Username: "admin", Status: "active"})
	if err := e.st.BootstrapAdmin(context.Background(), admin, "admin"); err != nil {
		t.Fatal(err)
	}
	code, body := e.userDo(t, "POST", "/api/v2/lab/platform/requests", session, map[string]any{
		"pool": "gpu-standard", "spec": map[string]any{"cpu_millicores": 1000, "memory_bytes": 1 << 30, "gpu_standard": 1, "gpu_type_id": "test-t4-16gb"},
		"duration_seconds": 3600, "reason": "GPU experiment",
	})
	if code != http.StatusCreated {
		t.Fatalf("create: %d %s", code, body)
	}
	var request struct {
		ID uuid.UUID `json:"id"`
	}
	if err := json.Unmarshal(body, &request); err != nil {
		t.Fatal(err)
	}
	code, body = e.userDo(t, "POST", "/api/v2/lab/platform/admin/requests/"+request.ID.String()+"/approve", adminSession, map[string]any{
		"valid_from": e.now.Format(time.RFC3339), "valid_until": e.now.Add(time.Hour).Format(time.RFC3339), "reason": "Approved for experiment",
	})
	if code != http.StatusOK {
		t.Fatalf("approve: %d %s", code, body)
	}
	code, body = e.userDo(t, "GET", "/api/v2/lab/platform/requests/"+request.ID.String(), session, nil)
	if code != http.StatusOK {
		t.Fatalf("detail: %d %s", code, body)
	}
	var detail struct {
		Status   string `json:"status"`
		Decision *struct {
			ActorID uuid.UUID `json:"actor_id"`
			Reason  string    `json:"reason"`
		} `json:"decision"`
	}
	if err := json.Unmarshal(body, &detail); err != nil {
		t.Fatal(err)
	}
	if detail.Status != "APPROVED" || detail.Decision == nil || detail.Decision.ActorID != admin || detail.Decision.Reason != "Approved for experiment" {
		t.Fatalf("member cannot see the public approval decision: %s", body)
	}
}

func TestHomeReportsCanonicalEnforcementToPortal(t *testing.T) {
	e := newEnv(t)
	u := uuid.New()
	ctx := context.Background()
	session := e.login(t, coder.User{ID: u, Username: "member", Status: "active"})
	if _, err := e.st.EnsureSubject(ctx, u, "member", ""); err != nil {
		t.Fatal(err)
	}
	for _, value := range []string{"project-quota", "project_quota"} {
		home, err := e.st.GetHome(ctx, u)
		if err != nil {
			t.Fatal(err)
		}
		limit := int64(32 << 20)
		home.Status, home.HardLimitBytes, home.Enforce = model.HomeReady, &limit, value
		if _, err := e.st.UpdateHome(ctx, *home, uuid.Nil); err != nil {
			t.Fatal(err)
		}
		code, body := e.userDo(t, "GET", "/api/v2/lab/platform/me/home", session, nil)
		if code != http.StatusOK {
			t.Fatalf("home: %d %s", code, body)
		}
		var result struct {
			Quota struct {
				Enforce string `json:"enforce"`
			} `json:"quota"`
		}
		if err := json.Unmarshal(body, &result); err != nil {
			t.Fatal(err)
		}
		if result.Quota.Enforce != "project_quota" {
			t.Fatalf("%q storage displays as unknown to the portal: %s", value, body)
		}
	}
}
