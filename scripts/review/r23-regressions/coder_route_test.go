package coderaccess

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"net/url"
	"testing"
	"time"

	"github.com/google/uuid"
)

// Match the official v2.38.7 wire shape observed with the existing RO token.
// The stream stays open: a one-shot reader must close it after the first event.
func TestCoordinatorR23OfficialMetadataStream(t *testing.T) {
	agent := agentJSON("workspace", "connected")
	agentID := agent["id"].(string)
	ws := workspaceJSON(wsID, ownerID, "mine", "running", []map[string]any{agent})
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Coder-Session-Token") != token {
			w.WriteHeader(http.StatusUnauthorized)
			return
		}
		switch r.URL.Path {
		case "/api/v2/workspaces/" + wsID:
			_ = json.NewEncoder(w).Encode(ws)
		case "/api/v2/workspaceagents/" + agentID + "/watch-metadata":
			w.Header().Set("Content-Type", "text/event-stream")
			fmt.Fprint(w, "event: data\ndata: [{\"description\":{\"key\":\"personal_disk_usage_v1\"},\"result\":{\"value\":\"{}\",\"collected_at\":\"2026-11-26T11:20:08Z\",\"error\":\"\"}}]\n\n")
			w.(http.Flusher).Flush()
			<-r.Context().Done()
		default:
			http.NotFound(w, r)
		}
	}))
	defer server.Close()
	base, _ := url.Parse(server.URL)
	client, err := New(testConfig(base))
	if err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), time.Second)
	defer cancel()
	raw, err := client.AgentMetadataOwn(ctx, uuid.MustParse(ownerID), uuid.MustParse(wsID))
	if err != nil {
		t.Fatalf("official metadata route/one-event SSE read failed: %v", err)
	}
	if !json.Valid(raw) {
		t.Fatalf("metadata event is not JSON: %q", raw)
	}
}
