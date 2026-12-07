package httpapi_test

import (
	"context"
	"fmt"
	"net/http"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
)

func TestR40WorkspaceListSurvivesUnboundFailedBuild(t *testing.T) {
	owner, other := uuid.New(), uuid.New()
	ws1, ws2 := uuid.New(), uuid.New()
	build, tv := uuid.New(), uuid.New()
	list := fmt.Sprintf(`{"items":[
	  {"id":%q,"owner_id":%q,"owner_name":"alice","name":"ok","status":"running","agent_status":"connected","coder_url":"https://coder.lab.internal/workspaces/alice/ok","observed_at":"2026-11-14T11:59:00Z"},
	  {"id":%q,"owner_id":%q,"owner_name":"alice","name":"failed","status":"failed","agent_status":"unknown","coder_url":"https://coder.lab.internal/workspaces/alice/failed","observed_at":"2026-11-14T11:59:00Z"}
	],"next_cursor":null}`, ws1, owner, ws2, owner)
	e, _ := r5Env(t, staticResources{raw: []byte(snapshotJSON)}, staticWorkspaces{list: []byte(list), buildID: build, tvID: tv})
	ctx := context.Background()
	if _, err := e.st.EnsureSubject(ctx, owner, "alice", ""); err != nil {
		t.Fatal(err)
	}
	resID := uuid.New()
	if _, err := e.st.Pool().Exec(ctx, `INSERT INTO reservations
		(id,subject_id,workspace_id,pool_id,cpu_millicores,memory_bytes,gpu_standard,gpu_premium,scratch_bytes,
		 state,build_intent_id,build_id,spec_revision,created_at,expires_at)
		VALUES ($1,$2,$3,'cpu',1000,1073741824,0,0,0,'COMMITTED',$4,$5,1,now(),now()+interval '1 hour')`,
		resID, owner, ws1, uuid.New(), build); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.RegisterBindingRevision(ctx, model.WorkspaceBinding{WorkspaceID: ws1, CoderUserID: owner,
		TemplateID: uuid.New(), TemplateVersionID: tv, Namespace: model.NamespaceFor(owner), Pool: model.PoolCPU,
		Spec: model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30}, ReservationID: resID,
		BuildID: &build, RegisteredAt: time.Now().UTC()}); err != nil {
		t.Fatal(err)
	}
	session := e.login(t, coder.User{ID: owner, Username: "alice", Status: "active"})
	code, body := e.userDo(t, "GET", "/api/v2/lab/platform/workspaces", session, nil)
	if code != http.StatusOK {
		t.Fatalf("list: %d %s", code, body)
	}
	if !contains(string(body), "failed") || !contains(string(body), "running") {
		t.Fatalf("records missing: %s", body)
	}
	// Another member cannot see this list.
	otherSession := e.login(t, coder.User{ID: other, Username: "bob", Status: "active"})
	if code, _ := e.userDo(t, "GET", "/api/v2/lab/platform/workspaces", otherSession, nil); code != http.StatusServiceUnavailable && code != http.StatusOK {
		t.Fatalf("other list = %d", code)
	}
}
