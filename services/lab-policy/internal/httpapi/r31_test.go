package httpapi_test

import (
	"context"
	"encoding/json"
	"fmt"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

type runtimeWorkspaces struct {
	list      []byte
	build, tv uuid.UUID
	meta      map[uuid.UUID][]byte
}

func (m runtimeWorkspaces) ListOwn(context.Context, uuid.UUID, int, string) (json.RawMessage, error) {
	return m.list, nil
}
func (m runtimeWorkspaces) ConnectionsOwn(context.Context, uuid.UUID, uuid.UUID) (json.RawMessage, error) {
	return nil, nil
}
func (m runtimeWorkspaces) AgentMetadataOwn(_ context.Context, _ uuid.UUID, ws uuid.UUID) (json.RawMessage, error) {
	return m.meta[ws], nil
}
func (m runtimeWorkspaces) WorkspaceBuildInfoOwn(context.Context, uuid.UUID, uuid.UUID) (uuid.UUID, uuid.UUID, *bool, error) {
	return m.build, m.tv, nil, nil
}

func runtimeMetadataJSON(build, agent, owner, ws, volume string, collected time.Time, gpus string) []byte {
	value := fmt.Sprintf(`{"schema_version":1,"owner_id":%q,"workspace_id":%q,"cpu":{"status":"fresh","limit_vcpu":8,"usage_vcpu":0.5,"usage_percent_of_limit":6.25},"memory":{"status":"fresh","limit_bytes":17179869184,"used_bytes":268435456,"includes_cache":true},"gpus_status":"none","gpus":%s,"disk":{"status":"fresh","path":"/home/user","volume":%q,"total_bytes":105607331840,"used_bytes":16777216,"available_bytes":105590554624}}`, owner, ws, gpus, volume)
	return []byte(fmt.Sprintf(`{"build_id":%q,"agent_id":%q,"agents":[{"metadata":[{"key":"workspace_runtime_v1","result":{"value":%q,"collected_at":%q}}]}]}`, build, agent, value, collected.Format(time.RFC3339)))
}

func TestR31WorkspaceUsageOwnershipBuildAndUnknowns(t *testing.T) {
	owner, other, ws := uuid.New(), uuid.New(), uuid.New()
	build, tv, agent := uuid.New(), uuid.New(), uuid.New()
	now := time.Date(2026, 11, 14, 12, 0, 0, 0, time.UTC)
	vol := "home-" + strings.ReplaceAll(owner.String(), "-", "")
	list := `{"items":[{"id":"` + ws.String() + `","owner_id":"` + owner.String() + `","owner_name":"r31","name":"ws","status":"running","agent_status":"connected","coder_url":"https://coder.lab.internal/workspaces/r31/ws","observed_at":"2026-12-01T11:59:00Z"}],"next_cursor":null}`
	meta := map[uuid.UUID][]byte{ws: runtimeMetadataJSON(build.String(), agent.String(), owner.String(), ws.String(), vol, now.Add(-time.Minute), `[]`)}
	e, _ := r5Env(t, staticResources{raw: []byte(snapshotJSON)}, runtimeWorkspaces{list: []byte(list), build: build, tv: tv, meta: meta})
	ctx := context.Background()
	for _, u := range []uuid.UUID{owner, other} {
		if _, err := e.st.EnsureSubject(ctx, u, "r31-"+u.String()[:8], ""); err != nil {
			t.Fatal(err)
		}
	}
	if _, err := e.st.Pool().Exec(ctx, `INSERT INTO workspace_bindings
		(workspace_id,coder_user_id,template_id,template_version_id,namespace,pool_id,cpu_millicores,
		 memory_bytes,gpu_standard,gpu_premium,scratch_bytes,reservation_id,build_id,registered_at,spec_revision)
		VALUES ($1,$2,$3,$4,$5,'cpu',8000,17179869184,0,0,0,$6,$7,$8,1)`,
		ws, owner, uuid.New(), tv, "coder-u-r31", uuid.New(), build, now); err != nil {
		t.Fatal(err)
	}
	tok := e.login(t, coder.User{ID: owner, Username: "r31", Status: "active"})
	code, body := e.userDo(t, "GET", "/api/v2/lab/platform/workspaces/"+ws.String()+"/usage", tok, nil)
	if code != 200 {
		t.Fatalf("usage: %d %s", code, body)
	}
	var out struct {
		Status  string     `json:"status"`
		BuildID *uuid.UUID `json:"build_id"`
		AgentID *uuid.UUID `json:"agent_id"`
		Spec    *struct {
			CPU int64 `json:"cpu_millicores"`
		} `json:"spec"`
		CPU struct {
			Limit   *float64 `json:"limit_vcpu"`
			Usage   *float64 `json:"usage_vcpu"`
			Percent *float64 `json:"usage_percent_of_limit"`
		} `json:"cpu"`
		Memory struct {
			Used          *int64 `json:"used_bytes"`
			IncludesCache bool   `json:"usage_includes_cache"`
		} `json:"memory"`
		GPUs []map[string]any `json:"gpus"`
		Disk struct {
			Total     *int64 `json:"total_bytes"`
			Used      *int64 `json:"used_bytes"`
			Available *int64 `json:"available_bytes"`
		} `json:"disk"`
	}
	if err := json.Unmarshal(body, &out); err != nil {
		t.Fatal(err)
	}

	if out.Status != "fresh" || out.BuildID == nil || *out.BuildID != build || out.AgentID == nil || *out.AgentID != agent ||
		out.Spec == nil || out.Spec.CPU != 8000 || out.CPU.Percent == nil || *out.CPU.Percent != 6.25 ||
		out.Memory.Used == nil || *out.Memory.Used != 268435456 || !out.Memory.IncludesCache ||
		out.Disk.Total == nil || *out.Disk.Total != 105607331840 || len(out.GPUs) != 0 {
		t.Fatalf("usage payload: %d %s", code, body)
	}
	// Old sample is stale and keeps its original collected_at.
	meta[ws] = runtimeMetadataJSON(build.String(), agent.String(), owner.String(), ws.String(), vol, now.Add(-5*time.Minute), `[]`)
	code, body = e.userDo(t, "GET", "/api/v2/lab/platform/workspaces/"+ws.String()+"/usage", tok, nil)
	if code != 200 || !strings.Contains(string(body), `"status":"stale"`) || !strings.Contains(string(body), `"collected_at":"2026-11-14T11:55:00Z"`) {
		t.Fatalf("stale usage: %d %s", code, body)
	}
	// Cross-user is not found.
	otherTok := e.login(t, coder.User{ID: other, Username: "r31-other", Status: "active"})
	if code, _ := e.userDo(t, "GET", "/api/v2/lab/platform/workspaces/"+ws.String()+"/usage", otherTok, nil); code != 404 {
		t.Fatalf("cross user = %d", code)
	}
	// Missing metadata -> unavailable, not zero.
	delete(meta, ws)
	code, body = e.userDo(t, "GET", "/api/v2/lab/platform/workspaces/"+ws.String()+"/usage", tok, nil)
	if code != 200 || !strings.Contains(string(body), `"status":"unavailable"`) || !strings.Contains(string(body), `"used_bytes":null`) {
		t.Fatalf("unavailable: %d %s", code, body)
	}
}
