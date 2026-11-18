package httpapi_test

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/httpapi"
	"lab.internal/lab-policy/internal/model"
)

func reviewNeverBody(uid, ws, build, reservation uuid.UUID) map[string]any {
	return map[string]any{
		"workspace_id": ws, "coder_user_id": uid, "namespace": "coder-u-" + uid.String(),
		"build_id": build, "reservation_id": reservation, "spec_revision": 1,
		"scan_id": uuid.New(), "observed_at": time.Now().UTC().Format(time.RFC3339),
		"list_complete": true, "pods": []string{}, "controllers": []string{}, "jobs": []string{},
		"workspace_terminated": true,
	}
}

// Match the official responses read from the candidate: build.status is
// failed/running/stopped/deleted; job.status carries succeeded. Deleted
// workspaces return 410 unless include_deleted=true is explicitly requested.
func TestCoordinatorR15HOfficialTerminalResponses(t *testing.T) {
	for _, tc := range []struct {
		name, originalStatus, jobStatus, latestStatus, latestTransition string
		deleted                                                         bool
		want                                                            int
	}{
		{"deleted_failed_build", "failed", "failed", "deleted", "delete", true, http.StatusOK},
		{"stopped_successful_start", "running", "succeeded", "stopped", "stop", false, http.StatusOK},
		{"running_despite_termination_hint", "running", "succeeded", "running", "start", false, http.StatusConflict},
	} {
		t.Run(tc.name, func(t *testing.T) {
			e := newEnv(t)
			uid, ws, build := uuid.New(), uuid.New(), uuid.New()
			reservation := seedNeverReservation(t, e, uid, ws, build)
			template, version, latest := uuid.New(), uuid.New(), uuid.New()
			if _, err := e.st.RegisterBindingRevision(t.Context(), model.WorkspaceBinding{
				WorkspaceID: ws, WorkspaceName: "review", CoderUserID: uid,
				TemplateID: template, TemplateVersionID: version, Namespace: model.NamespaceFor(uid),
				Pool: model.PoolCPU, Spec: model.Spec{CPUMillicores: 2000, MemoryBytes: 4 << 30},
				ReservationID: reservation, BuildID: &build, SpecRevision: 1, RegisteredAt: e.now,
			}); err != nil {
				t.Fatal(err)
			}
			upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				w.Header().Set("Content-Type", "application/json")
				if r.Header.Get("Coder-Session-Token") != "synthetic-read-token" {
					w.WriteHeader(http.StatusUnauthorized)
					return
				}
				switch r.URL.Path {
				case "/api/v2/workspacebuilds/" + build.String():
					_ = json.NewEncoder(w).Encode(map[string]any{
						"id": build, "workspace_id": ws, "workspace_owner_id": uid,
						"template_version_id": version,
						"status":              tc.originalStatus, "transition": "start",
						"job": map[string]any{"status": tc.jobStatus},
					})
				case "/api/v2/workspacebuilds/" + latest.String():
					_ = json.NewEncoder(w).Encode(map[string]any{
						"id": latest, "workspace_id": ws, "workspace_owner_id": uid,
						"template_version_id": version, "transition": tc.latestTransition,
						"status": tc.latestStatus, "job": map[string]any{"status": "succeeded"},
					})
				case "/api/v2/workspaces/" + ws.String():
					if tc.deleted && r.URL.Query().Get("include_deleted") != "true" {
						w.WriteHeader(http.StatusGone)
						_ = json.NewEncoder(w).Encode(map[string]string{"message": "Workspace was deleted; use include_deleted=true"})
						return
					}
					_ = json.NewEncoder(w).Encode(map[string]any{
						"id": ws, "owner_id": uid, "template_id": template,
						"latest_build": map[string]any{
							"id": latest, "workspace_id": ws, "workspace_owner_id": uid,
							"transition": tc.latestTransition, "status": tc.latestStatus,
							"job": map[string]any{"status": "succeeded"},
						},
					})
				default:
					http.NotFound(w, r)
				}
			}))
			t.Cleanup(upstream.Close)
			s := &httpapi.Server{Store: e.st, Coder: coder.New(upstream.URL, "synthetic-read-token"),
				Tokens: map[string]string{runtimeToken: "runtime"}}
			releaseAPI := httptest.NewServer(s.InternalHandler())
			t.Cleanup(releaseAPI.Close)
			e.internal = releaseAPI
			status, body := e.serviceDo(t, "POST", "/internal/v1/workspaces/"+ws.String()+"/released-never-created",
				runtimeToken, reviewNeverBody(uid, ws, build, reservation))
			if status != tc.want {
				t.Fatalf("official response shape: want %d, got %d: %s", tc.want, status, body)
			}
		})
	}
}

func TestCoordinatorR15HRequiresExplicitCompleteLists(t *testing.T) {
	e := newEnv(t)
	uid, ws, build := uuid.New(), uuid.New(), uuid.New()
	reservation := seedNeverReservation(t, e, uid, ws, build)
	e.coder.builds[build] = coder.Build{ID: build, WorkspaceID: ws, Status: "failed", Transition: "start"}
	body := reviewNeverBody(uid, ws, build, reservation)
	delete(body, "controllers")
	delete(body, "jobs")
	status, data := e.serviceDo(t, "POST", "/internal/v1/workspaces/"+ws.String()+"/released-never-created", runtimeToken, body)
	if status != http.StatusBadRequest {
		t.Fatalf("omitted lists must not count as complete empty scans: got %d: %s", status, data)
	}
}
