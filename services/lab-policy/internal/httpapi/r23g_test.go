package httpapi_test

import (
	"context"
	"encoding/json"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

func TestR23GWorkspaceBuildMismatchHidesSpec(t *testing.T) {
	owner, ws := uuid.New(), uuid.New()
	now := time.Date(2026, 11, 26, 12, 0, 0, 0, time.UTC)
	officialBuild, officialTV := uuid.New(), uuid.New()
	oldBuild, oldTV := uuid.New(), uuid.New()
	outdated := true
	list := `{"items":[{"id":"` + ws.String() + `","owner_id":"` + owner.String() + `","owner_name":"alice","name":"a","status":"stopped","agent_status":"disconnected","coder_url":"https://coder.lab.internal/workspaces/alice/a","observed_at":"2026-11-26T11:59:00Z"}],"next_cursor":null}`
	e, _ := r5Env(t, staticResources{raw: []byte(snapshotJSON)}, staticWorkspaces{list: []byte(list), buildID: officialBuild, tvID: officialTV, outdated: &outdated})
	if _, err := e.st.EnsureSubject(context.Background(), owner, "alice", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(context.Background(), `INSERT INTO workspace_bindings
		(workspace_id,coder_user_id,template_id,template_version_id,namespace,pool_id,cpu_millicores,
		 memory_bytes,gpu_standard,gpu_premium,scratch_bytes,reservation_id,build_id,registered_at,spec_revision)
		VALUES ($1,$2,$3,$4,$5,'cpu',1000,2147483648,0,0,0,$6,$7,$8,1)`,
		ws, owner, uuid.New(), oldTV, "coder-u-alice", uuid.New(), oldBuild, now); err != nil {
		t.Fatal(err)
	}
	tok := e.login(t, coder.User{ID: owner, Username: "alice", Status: "active"})
	code, body := e.userDo(t, "GET", "/api/v2/lab/platform/workspaces", tok, nil)
	if code != 200 {
		t.Fatalf("list: %d %s", code, body)
	}
	if strings.Contains(string(body), `"spec"`) {
		t.Fatalf("old binding spec leaked on new build: %s", body)
	}
	var out struct {
		Items []struct {
			TemplateVersionID *uuid.UUID `json:"template_version_id"`
			Outdated          *bool      `json:"template_outdated"`
		} `json:"items"`
	}
	if err := json.Unmarshal(body, &out); err != nil {
		t.Fatal(err)
	}
	if len(out.Items) != 1 || out.Items[0].TemplateVersionID == nil || *out.Items[0].TemplateVersionID != officialTV || out.Items[0].Outdated == nil || !*out.Items[0].Outdated {
		t.Fatalf("official version/outdated: %s", body)
	}
}
