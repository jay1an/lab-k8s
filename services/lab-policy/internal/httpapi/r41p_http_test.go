package httpapi_test

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
)

func TestR41PStoppedBuildShowsReleasedLease(t *testing.T) {
	owner, ws, startBuild, stopBuild, tv := uuid.New(), uuid.New(), uuid.New(), uuid.New(), uuid.New()
	list := fmt.Sprintf(`{"items":[{"id":%q,"owner_id":%q,"owner_name":"alice","name":"stopped","status":"stopped","agent_status":"disconnected","coder_url":"https://coder.lab.internal/workspaces/alice/stopped","observed_at":"2026-12-11T00:00:00Z"}],"next_cursor":null}`, ws, owner)
	e, _ := r5Env(t, staticResources{raw: []byte(snapshotJSON)}, staticWorkspaces{list: []byte(list), buildID: stopBuild, tvID: tv, transition: "stop", status: "stopped",
		history: []coder.Build{
			{ID: stopBuild, BuildNumber: 2, WorkspaceID: ws, WorkspaceOwnerID: owner, TemplateVersionID: tv, Transition: "stop", Status: "stopped", Job: coder.Job{Status: "succeeded"}},
			{ID: startBuild, BuildNumber: 1, WorkspaceID: ws, WorkspaceOwnerID: owner, TemplateVersionID: tv, Transition: "start", Status: "running", Job: coder.Job{Status: "succeeded"}},
		}})
	ctx := context.Background()
	if _, err := e.st.EnsureSubject(ctx, owner, "alice", ""); err != nil {
		t.Fatal(err)
	}
	resID := uuid.New()
	if _, err := e.st.Pool().Exec(ctx, `INSERT INTO reservations
		(id,subject_id,workspace_id,pool_id,cpu_millicores,memory_bytes,gpu_standard,gpu_premium,scratch_bytes,
		 state,build_intent_id,build_id,spec_revision,extra_gpu_cards,created_at,expires_at,released_at)
		VALUES ($1,$2,$3,'gpu-standard',1000,1073741824,2,0,0,'COMMITTED',$4,$5,1,1,now(),now()+interval '1 hour',NULL)`,
		resID, owner, ws, uuid.New(), startBuild); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.RegisterBindingRevision(ctx, model.WorkspaceBinding{WorkspaceID: ws, CoderUserID: owner,
		TemplateID: uuid.New(), TemplateVersionID: tv, Namespace: model.NamespaceFor(owner), Pool: model.PoolGPUStandard,
		Spec: model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30, GPUStandard: 2}, ReservationID: resID,
		BuildID: &startBuild, RegisteredAt: time.Now().UTC()}); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(ctx, `UPDATE reservations SET state='RELEASED', released_at=now() WHERE id=$1`, resID); err != nil {
		t.Fatal(err)
	}
	session := e.login(t, coder.User{ID: owner, Username: "alice", Status: "active"})
	code, body := e.userDo(t, "GET", "/api/v2/lab/platform/workspaces", session, nil)
	if code != http.StatusOK {
		t.Fatalf("list: %d %s", code, body)
	}
	var out struct {
		Items []struct {
			ExtraState    string     `json:"extra_state"`
			Extra         *int       `json:"extra_gpu_cards"`
			Base          *int       `json:"base_gpu_cards"`
			ReservationID *uuid.UUID `json:"reservation_id"`
		} `json:"items"`
	}
	if err := json.Unmarshal(body, &out); err != nil {
		t.Fatal(err)
	}
	if len(out.Items) != 1 || out.Items[0].ExtraState != "released" || out.Items[0].Extra == nil || *out.Items[0].Extra != 1 ||
		out.Items[0].Base == nil || *out.Items[0].Base != 1 || out.Items[0].ReservationID == nil || *out.Items[0].ReservationID != resID {
		t.Fatalf("released lease: %s", body)
	}
}
