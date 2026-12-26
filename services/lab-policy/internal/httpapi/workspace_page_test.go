package httpapi_test

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/coderaccess"
	"lab.internal/lab-policy/internal/model"
)

// A stopped CPU workspace has no temporary GPU lease. Reading one page
// must not re-read its workspace and entire build history for every row.
func TestWorkspacePageReadsCoderOnce(t *testing.T) {
	owner, version := uuid.New(), uuid.New()
	var calls atomic.Int64
	var rows []map[string]any
	details := map[string]any{}
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		calls.Add(1)
		w.Header().Set("Content-Type", "application/json")
		enc := json.NewEncoder(w)
		switch r.URL.Path {
		case "/api/v2/users/" + owner.String():
			_ = enc.Encode(map[string]any{"id": owner, "username": "alice"})
		case "/api/v2/workspaces":
			_ = enc.Encode(map[string]any{"workspaces": rows, "count": len(rows)})
		default:
			if obj, ok := details[r.URL.Path]; ok {
				_ = enc.Encode(obj)
				return
			}
			http.NotFound(w, r)
		}
	}))
	defer upstream.Close()
	client, err := coderaccess.New(coderaccess.Config{
		APIBaseURL: mustURL(t, upstream.URL), AccessURL: mustURL(t, "https://coder.lab.internal"),
		AppHostname: "*.apps.lab.internal", Token: "fixture", Timeout: time.Second,
	})
	if err != nil {
		t.Fatal(err)
	}
	e, _ := r5Env(t, nil, client)
	ctx := context.Background()
	if _, err := e.st.EnsureSubject(ctx, owner, "alice", ""); err != nil {
		t.Fatal(err)
	}
	for i := 0; i < 20; i++ {
		ws, start, stop, res := uuid.New(), uuid.New(), uuid.New(), uuid.New()
		row := map[string]any{
			"id": ws, "owner_id": owner, "owner_name": "alice", "name": fmt.Sprintf("cpu-%d", i), "outdated": i == 2,
			"latest_build": map[string]any{"id": stop, "status": "stopped", "transition": "stop", "build_number": 2,
				"template_version_id": version, "workspace_id": ws, "workspace_owner_id": owner},
		}
		rows = append(rows, row)
		details["/api/v2/workspaces/"+ws.String()] = row
		details["/api/v2/workspaces/"+ws.String()+"/builds"] = []coder.Build{
			{ID: stop, BuildNumber: 2, WorkspaceID: ws, WorkspaceOwnerID: owner, TemplateVersionID: version, Transition: "stop", Status: "stopped", Job: coder.Job{Status: "succeeded"}},
			{ID: start, BuildNumber: 1, WorkspaceID: ws, WorkspaceOwnerID: owner, TemplateVersionID: version, Transition: "start", Status: "running", Job: coder.Job{Status: "succeeded"}},
		}
		if _, err := e.st.Pool().Exec(ctx, `INSERT INTO reservations
            (id,subject_id,workspace_id,pool_id,cpu_millicores,memory_bytes,gpu_standard,gpu_premium,scratch_bytes,
            state,build_intent_id,build_id,spec_revision,extra_gpu_cards,created_at,expires_at,released_at)
            VALUES ($1,$2,$3,'gpu-standard',1000,1073741824,0,0,0,'COMMITTED',$4,$5,1,0,now(),now()+interval '1 hour',NULL)`,
			res, owner, ws, uuid.New(), start); err != nil {
			t.Fatal(err)
		}
		if _, err := e.st.RegisterBindingRevision(ctx, model.WorkspaceBinding{
			WorkspaceID: ws, CoderUserID: owner, TemplateID: uuid.New(), TemplateVersionID: version,
			Namespace: model.NamespaceFor(owner), Pool: model.PoolGPUStandard,
			Spec: model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30}, ReservationID: res, BuildID: &start, RegisteredAt: time.Now().UTC(),
		}); err != nil {
			t.Fatal(err)
		}
		if _, err := e.st.Pool().Exec(ctx, `UPDATE reservations SET state='RELEASED', released_at=now() WHERE id=$1`, res); err != nil {
			t.Fatal(err)
		}
	}
	session := e.login(t, coder.User{ID: owner, Username: "alice", Status: "active"})
	code, body := e.userDo(t, "GET", "/api/v2/lab/platform/workspaces?limit=20", session, nil)
	var out struct {
		Items []struct {
			Template uuid.UUID `json:"template_version_id"`
			Outdated *bool     `json:"template_outdated"`
			Status   string    `json:"status"`
		} `json:"items"`
	}
	if code != 200 || json.Unmarshal(body, &out) != nil || len(out.Items) != len(rows) {
		t.Fatalf("page %d: %s", code, body)
	}
	for j, item := range out.Items {
		if item.Template != version || item.Outdated == nil || *item.Outdated != (j == 2) || item.Status != "stopped" {
			t.Fatalf("row %d inconsistent", j)
		}
	}
	for _, key := range []string{"build_id", "reservation_id", "extra_state", "spec"} {
		if strings.Contains(string(body), `"`+key+`"`) {
			t.Fatalf("exposed %s", key)
		}
	}
	t.Logf("Coder requests=%d for %d stopped workspaces", calls.Load(), len(rows))
	if calls.Load() != 2 {
		t.Fatal("wanted one owner lookup and one page")
	}
}

func TestWorkspacePageRejectsUnverifiedEnrichment(t *testing.T) {
	owner := uuid.New()
	valid := workspaceListJSON(owner)
	for label, body := range map[string]string{
		"null items":          `{"items":null,"next_cursor":null}`,
		"unverified lease":    strings.Replace(valid, `"name":`, `"extra_state":"released","name":`, 1),
		"unverified spec":     strings.Replace(valid, `"name":`, `"spec":{"cpu_millicores":1000,"memory_bytes":123},"name":`, 1),
		"unverified reminder": strings.Replace(valid, `"name":`, `"gpu_release_suggested":true,"name":`, 1),
	} {
		t.Run(label, func(t *testing.T) {
			e, _ := r5Env(t, nil, staticWorkspaces{list: []byte(body)})
			token := e.login(t, coder.User{ID: owner, Username: "alice", Status: "active"})
			code, out := e.userDo(t, "GET", "/api/v2/lab/platform/workspaces", token, nil)
			if code != 503 {
				t.Fatalf("expected safe 503, got %d %s", code, out)
			}
		})
	}
}
