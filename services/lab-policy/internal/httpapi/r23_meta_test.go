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

type metaWorkspaces struct {
	list []byte
	meta map[uuid.UUID][]byte
}

func (m metaWorkspaces) ListOwn(context.Context, uuid.UUID, int, string) (json.RawMessage, error) {
	return m.list, nil
}
func (m metaWorkspaces) ConnectionsOwn(context.Context, uuid.UUID, uuid.UUID) (json.RawMessage, error) {
	return nil, nil
}
func (m metaWorkspaces) AgentMetadataOwn(_ context.Context, _ uuid.UUID, ws uuid.UUID) (json.RawMessage, error) {
	return m.meta[ws], nil
}

func TestR23HomeDiskUsageMetadataSelection(t *testing.T) {
	owner, ws := uuid.New(), uuid.New()
	now := time.Date(2026, 11, 14, 12, 0, 0, 0, time.UTC)
	vol := "pvc-r23"
	list := []byte(`{"items":[{"id":"` + ws.String() + `","owner_id":"` + owner.String() + `","owner_name":"alice","name":"a","status":"running","agent_status":"connected","coder_url":"https://coder.lab.internal/workspaces/alice/a","observed_at":"2026-11-26T11:59:00Z"}],"next_cursor":null}`)
	mk := func(ownerID, wsID, volume string, used int64, at time.Time) []byte {
		value := `{"schema_version":1,"owner_id":"` + ownerID + `","workspace_id":"` + wsID + `","volume_name":"` + volume + `","total_bytes":1000,"used_bytes":100,"available_bytes":900}`
		return []byte(`{"agents":[{"metadata":[{"key":"personal_disk_usage_v1","result":{"value":` + jsonQuote(value) + `,"collected_at":"` + at.Format(time.RFC3339) + `"}}]}]}`)
	}
	e, _ := r5Env(t, staticResources{raw: []byte(snapshotJSON)}, metaWorkspaces{list: list, meta: map[uuid.UUID][]byte{
		ws: mk(owner.String(), ws.String(), vol, 100, now.Add(-time.Minute)),
	}})
	if _, err := e.st.EnsureSubject(context.Background(), owner, "alice", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(context.Background(), `UPDATE homes SET status='READY', hard_limit_bytes=1073741824, enforce='longhorn', volume_name=$2 WHERE coder_user_id=$1`, owner, vol); err != nil {
		t.Fatal(err)
	}
	tok := e.login(t, coder.User{ID: owner, Username: "alice", Status: "active"})
	code, body := e.userDo(t, "GET", "/api/v2/lab/platform/me/home", tok, nil)
	if code != 200 || !strings.Contains(string(body), `"status":"fresh"`) || !strings.Contains(string(body), `"total_bytes":1000`) {
		t.Fatalf("fresh metadata: %d %s", code, body)
	}
}

func jsonQuote(s string) string { b, _ := json.Marshal(s); return string(b) }
