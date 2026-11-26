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

func TestR23WorkspaceSpecAndHomeDiskUnavailable(t *testing.T) {
	owner, ws := uuid.New(), uuid.New()
	now := time.Date(2026, 11, 26, 12, 0, 0, 0, time.UTC)
	buildID, tv := uuid.New(), uuid.New()
	list := `{"items":[{"id":"` + ws.String() + `","owner_id":"` + owner.String() + `","owner_name":"alice","name":"alice-dev","status":"stopped","agent_status":"disconnected","coder_url":"https://coder.lab.internal/workspaces/alice/alice-dev","observed_at":"2026-11-26T11:59:00Z"}],"next_cursor":null}`
	e, _ := r5Env(t, staticResources{raw: []byte(snapshotJSON)}, staticWorkspaces{list: []byte(list), buildID: buildID, tvID: tv})
	if _, err := e.st.EnsureSubject(context.Background(), owner, "alice", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(context.Background(), `INSERT INTO workspace_bindings
		(workspace_id,coder_user_id,template_id,template_version_id,namespace,pool_id,cpu_millicores,
		 memory_bytes,gpu_standard,gpu_premium,scratch_bytes,reservation_id,build_id,registered_at,spec_revision)
		VALUES ($1,$2,$3,$4,$5,'cpu',1000,2147483648,0,0,0,$6,$7,$8,3)`,
		ws, owner, uuid.New(), tv, "coder-u-alice", uuid.New(), buildID, now); err != nil {
		t.Fatal(err)
	}
	session := e.login(t, coder.User{ID: owner, Username: "alice", Status: "active"})
	code, body := e.userDo(t, "GET", "/api/v2/lab/platform/workspaces", session, nil)
	if code != 200 {
		t.Fatalf("list: %d %s", code, body)
	}
	var out struct {
		Items []struct {
			Spec *struct {
				CPU int64 `json:"cpu_millicores"`
				Mem int64 `json:"memory_bytes"`
			} `json:"spec"`
			TemplateVersionID *uuid.UUID `json:"template_version_id"`
		} `json:"items"`
	}
	if err := json.Unmarshal(body, &out); err != nil {
		t.Fatal(err)
	}
	if len(out.Items) != 1 || out.Items[0].Spec == nil || out.Items[0].Spec.CPU != 1000 || out.Items[0].Spec.Mem != 2147483648 ||
		out.Items[0].TemplateVersionID == nil || *out.Items[0].TemplateVersionID != tv {
		t.Fatalf("spec: %s", body)
	}
	// Stopped is still configuration, not current usage.
	if !strings.Contains(string(body), `"status":"stopped"`) {
		t.Fatalf("stopped: %s", body)
	}

}
