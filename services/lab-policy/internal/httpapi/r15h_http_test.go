package httpapi_test

import (
	"context"
	"net/http"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

func seedNeverReservation(t *testing.T, e *env, uid, ws, build uuid.UUID) uuid.UUID {
	t.Helper()
	ctx := context.Background()
	if _, err := e.st.EnsureSubject(ctx, uid, "never-http", ""); err != nil {
		t.Fatal(err)
	}
	res := uuid.New()
	now := e.now
	if _, err := e.st.Pool().Exec(ctx, `INSERT INTO reservations
		(id,subject_id,workspace_id,pool_id,cpu_millicores,memory_bytes,gpu_standard,gpu_premium,
		 scratch_bytes,state,adds_workspace,build_intent_id,created_at,expires_at,build_id,spec_revision)
		VALUES ($1,$2,$3,'cpu',2000,4294967296,0,0,0,'RESERVED',true,$4,$5,$6,$7,1)`,
		res, uid, ws, uuid.New(), now, now.Add(time.Hour), build); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(ctx, `UPDATE ledger SET reserved_cpu=2000, reserved_memory=4294967296,
		reserved_workspaces=1 WHERE coder_user_id=$1`, uid); err != nil {
		t.Fatal(err)
	}
	e.coder.ws[ws] = coder.Workspace{ID: ws, OwnerID: uid}
	return res
}

func TestR15HNeverCreatedHTTPPath(t *testing.T) {
	e := newEnv(t)
	uid, ws, build := uuid.New(), uuid.New(), uuid.New()
	res := seedNeverReservation(t, e, uid, ws, build)
	body := map[string]any{"workspace_id": ws, "coder_user_id": uid,
		"namespace": "coder-u-" + uid.String(), "build_id": build, "reservation_id": res,
		"spec_revision": 1, "scan_id": uuid.New(), "list_complete": true,
		"pods": []string{}, "controllers": []string{}, "jobs": []string{},
		"observed_at": time.Now().UTC().Format(time.RFC3339)}
	// Queue/in-progress build is not eligible.
	e.coder.builds[build] = coder.Build{ID: build, WorkspaceID: ws, Status: "running", Transition: "start"}
	if code, _ := e.serviceDo(t, "POST", "/internal/v1/workspaces/"+ws.String()+"/released-never-created", runtimeToken, body); code != http.StatusConflict {
		t.Fatalf("running build = %d", code)
	}
	// Unknown upstream keeps the reservation and returns retryable.
	delete(e.coder.builds, build)
	if code, _ := e.serviceDo(t, "POST", "/internal/v1/workspaces/"+ws.String()+"/released-never-created", runtimeToken, body); code != http.StatusServiceUnavailable {
		t.Fatalf("unknown upstream = %d", code)
	}
	// A controller that can still create a Pod is not eligible.
	e.coder.builds[build] = coder.Build{ID: build, WorkspaceID: ws, Status: "failed", Transition: "start"}
	bad := map[string]any{}
	for k, v := range body {
		bad[k] = v
	}
	bad["controllers"] = []string{"deployment/ws"}
	if code, _ := e.serviceDo(t, "POST", "/internal/v1/workspaces/"+ws.String()+"/released-never-created", runtimeToken, bad); code != http.StatusBadRequest {
		t.Fatalf("controller list = %d", code)
	}
	// Terminal failed build with empty complete lists releases.
	e.coder.ws[ws] = coder.Workspace{ID: ws, OwnerID: uid, LatestBuild: &coder.Build{
		ID: uuid.New(), WorkspaceID: ws, WorkspaceOwnerID: uid, Status: "stopped",
		Transition: "stop", Job: coder.Job{Status: "succeeded"}}}
	if code, data := e.serviceDo(t, "POST", "/internal/v1/workspaces/"+ws.String()+"/released-never-created", runtimeToken, body); code != http.StatusOK {
		t.Fatalf("release = %d %s", code, data)
	}
	acct, _ := e.st.GetAccount(context.Background(), uid)
	if acct.Reserved.CPUMillicores != 0 {
		t.Fatalf("not refunded: %+v", acct.Reserved)
	}
	// Replay is a success and does not refund again.
	if code, _ := e.serviceDo(t, "POST", "/internal/v1/workspaces/"+ws.String()+"/released-never-created", runtimeToken, body); code != http.StatusOK {
		t.Fatalf("replay = %d", code)
	}
}
