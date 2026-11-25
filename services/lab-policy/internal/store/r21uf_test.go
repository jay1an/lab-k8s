package store_test

import (
	"context"
	"testing"
	"time"

	"github.com/google/uuid"
)

func TestRuntimeLatestBindingIsSelectedBeforeTerminalFilter(t *testing.T) {
	st := newStore(t)
	u := storageUserWithBudget(t, st)
	ctx := context.Background()
	now := time.Now().UTC()
	ws := []uuid.UUID{uuid.New(), uuid.New(), uuid.New()}
	type gen struct {
		r     uuid.UUID
		state string
		rev   int64
	}
	gens := [][]gen{
		{{uuid.New(), "COMMITTED", 1}, {uuid.New(), "RELEASED", 2}},
		{{uuid.New(), "RELEASED", 1}, {uuid.New(), "COMMITTED", 2}},
		{{uuid.New(), "EXPIRED", 1}, {uuid.New(), "RESERVED", 2}},
	}
	for wi, list := range gens {
		for _, g := range list {
			expires := now.Add(time.Hour)
			if g.state == "RESERVED" {
				expires = now.Add(-time.Hour)
			}
			if _, err := st.Pool().Exec(ctx, `INSERT INTO reservations
				(id,subject_id,workspace_id,pool_id,cpu_millicores,memory_bytes,gpu_standard,gpu_premium,
				 scratch_bytes,state,build_intent_id,created_at,expires_at)
				VALUES ($1,$2,$3,'cpu',1000,1073741824,0,0,0,$4,$5,$6,$7)`,
				g.r, u, ws[wi], g.state, uuid.New(), now, expires); err != nil {
				t.Fatal(err)
			}
			if _, err := st.Pool().Exec(ctx, `INSERT INTO workspace_bindings
				(workspace_id,coder_user_id,template_id,template_version_id,namespace,pool_id,cpu_millicores,
				 memory_bytes,gpu_standard,gpu_premium,scratch_bytes,reservation_id,registered_at,spec_revision)
				VALUES ($1,$2,$3,$4,$5,'cpu',1000,1073741824,0,0,0,$6,$7,$8)`,
				ws[wi], u, uuid.New(), uuid.New(), "coder-u-"+uuid.NewString(), g.r, now, g.rev); err != nil {
				t.Fatal(err)
			}
		}
	}
	ds, err := st.DesiredStateSnapshot(ctx)
	if err != nil {
		t.Fatal(err)
	}
	got := map[uuid.UUID]uuid.UUID{}
	for _, user := range ds.Users {
		if user.UserID != u {
			continue
		}
		for _, w := range user.Workspaces {
			got[w.ID] = mustUUID(t, w.ReservationID)
		}
	}
	if _, ok := got[ws[0]]; ok {
		t.Fatalf("latest RELEASED fell back to old COMMITTED: %v", got)
	}
	if got[ws[1]] != gens[1][1].r {
		t.Fatalf("new COMMITTED not selected: %v", got)
	}
	if got[ws[2]] != gens[2][1].r {
		t.Fatalf("new RESERVED not selected: %v", got)
	}
	if len(got) != 2 {
		t.Fatalf("workspaces = %v", got)
	}
}

func mustUUID(t *testing.T, s string) uuid.UUID {
	t.Helper()
	x, err := uuid.Parse(s)
	if err != nil {
		t.Fatal(err)
	}
	return x
}
