package coderaccess

import (
	"context"
	"fmt"
	"net/http"
	"net/http/httptest"
	"net/url"
	"testing"
	"time"

	"github.com/google/uuid"
)

func TestAgentMetadataOwnUsesSSEWatchMetadata(t *testing.T) {
	owner, ws, agent := uuid.New(), uuid.New(), uuid.New()
	value := `{"schema_version":1,"owner_id":"` + owner.String() + `","workspace_id":"` + ws.String() + `","volume_name":"pvc-x","total_bytes":100,"used_bytes":10,"available_bytes":90}`
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch {
		case r.URL.Path == "/api/v2/workspaces/"+ws.String():
			_, _ = w.Write([]byte(`{"id":"` + ws.String() + `","owner_id":"` + owner.String() + `","latest_build":{"id":"` + uuid.NewString() + `","template_version_id":"` + uuid.NewString() + `","status":"running","resources":[{"agents":[{"id":"` + agent.String() + `","status":"connected"}]}]}}`))
		case r.URL.Path == "/api/v2/workspaceagents/"+agent.String()+"/watch-metadata":
			w.Header().Set("Content-Type", "text/event-stream")
			_, _ = fmt.Fprintf(w, "event: data\ndata: [{\"description\":{\"key\":\"personal_disk_usage_v1\"},\"result\":{\"value\":%q,\"collected_at\":\"2026-11-26T11:20:08Z\",\"error\":\"\"}}]\n\n", value)
		default:
			http.NotFound(w, r)
		}
	}))
	defer srv.Close()
	base, _ := url.Parse(srv.URL)
	cfg := testConfig(base)
	cfg.Timeout = 2 * time.Second
	c, err := New(cfg)
	if err != nil {
		t.Fatal(err)
	}
	raw, err := c.AgentMetadataOwn(context.Background(), owner, ws)
	if err != nil {
		t.Fatal(err)
	}
	if !containsJSON(raw, "personal_disk_usage_v1") || !containsJSON(raw, "2026-11-26T11:20:08Z") {
		t.Fatalf("metadata: %s", raw)
	}
}

func containsJSON(raw []byte, s string) bool { return len(raw) > 0 && stringContains(string(raw), s) }
func stringContains(s, sub string) bool {
	for i := 0; i+len(sub) <= len(s); i++ {
		if s[i:i+len(sub)] == sub {
			return true
		}
	}
	return false
}
