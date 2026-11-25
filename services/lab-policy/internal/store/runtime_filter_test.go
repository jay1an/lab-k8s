package store_test

import (
	"context"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func TestRuntimeDesiredExcludesOnlyTerminalReservations(t *testing.T) {
	st := newStore(t)
	u := storageUserWithBudget(t, st)
	ctx := context.Background()
	now := time.Now().UTC()
	type row struct {
		w  uuid.UUID
		r  uuid.UUID
		st string
	}
	rows := []row{
		{uuid.New(), uuid.New(), "COMMITTED"},
		{uuid.New(), uuid.New(), "RESERVED"},
		{uuid.New(), uuid.New(), "RELEASED"},
		{uuid.New(), uuid.New(), "EXPIRED"},
	}
	for _, x := range rows {
		expires := now.Add(time.Hour)
		if x.st == "RESERVED" {
			expires = now.Add(-time.Hour)
		} // expired time but still RESERVED
		if _, err := st.Pool().Exec(ctx, `INSERT INTO reservations
			(id,subject_id,workspace_id,pool_id,cpu_millicores,memory_bytes,gpu_standard,gpu_premium,
			 scratch_bytes,state,build_intent_id,created_at,expires_at)
			VALUES ($1,$2,$3,'cpu',1000,1073741824,0,0,0,$4,$5,$6,$7)`,
			x.r, u, x.w, x.st, uuid.New(), now, expires); err != nil {
			t.Fatal(err)
		}
		if _, err := st.Pool().Exec(ctx, `INSERT INTO workspace_bindings
			(workspace_id,coder_user_id,template_id,template_version_id,namespace,pool_id,cpu_millicores,
			 memory_bytes,gpu_standard,gpu_premium,scratch_bytes,reservation_id,registered_at,spec_revision)
			VALUES ($1,$2,$3,$4,$5,'cpu',1000,1073741824,0,0,0,$6,$7,1)`,
			x.w, u, uuid.New(), uuid.New(), "coder-u-"+uuid.NewString(), x.r, now); err != nil {
			t.Fatal(err)
		}
	}
	ds, err := st.DesiredStateSnapshot(ctx)
	if err != nil {
		t.Fatal(err)
	}
	var got []string
	for _, user := range ds.Users {
		if user.UserID != u {
			continue
		}
		for _, ws := range user.Workspaces {
			for _, x := range rows {
				if ws.ID == x.w {
					got = append(got, x.st)
				}
			}
		}
	}
	if len(got) != 2 {
		t.Fatalf("runtime desired workspaces = %v, want COMMITTED+RESERVED only", got)
	}
	seen := map[string]bool{}
	for _, s := range got {
		seen[s] = true
	}
	if !seen["COMMITTED"] || !seen["RESERVED"] {
		t.Fatalf("missing live states: %v", got)
	}
	if seen["RELEASED"] || seen["EXPIRED"] {
		t.Fatalf("terminal state leaked: %v", got)
	}

	// A Runtime observation for a released workspace is still rejected by the
	// existing fencing path; no filtering/accepted shortcut was added.
	accepted, rejected, _, err := st.RecordObservations(ctx, []store.Observation{{
		WorkspaceID: rows[2].w, CoderUserID: u, Namespace: model.NamespaceFor(u),
		Kind: "pod", Name: "stale-pod", State: "inactive",
	}})
	if err != nil {
		t.Fatal(err)
	}
	if accepted != 0 || len(rejected) == 0 {
		t.Fatalf("released observation accepted=%d rejected=%v", accepted, rejected)
	}
}
