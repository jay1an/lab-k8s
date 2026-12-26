package store_test

import (
	"context"
	"errors"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/store"
)

// A page must pick revisions in the same order as admission. Filtering by
// owner first would resurrect an older registration in a transferred row.
func TestWorkspacePageMatchesLatestOwnerAndReservation(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	now := time.Now().UTC()
	owner, other := uuid.New(), uuid.New()
	for name, id := range map[string]uuid.UUID{"alice": owner, "bob": other} {
		if _, err := st.EnsureSubject(ctx, id, name, ""); err != nil {
			t.Fatal(err)
		}
	}
	add := func(id, user uuid.UUID, revision, resRevision int64) (uuid.UUID, uuid.UUID) {
		t.Helper()
		reservation, build := uuid.New(), uuid.New()
		_, err := st.Pool().Exec(ctx, `INSERT INTO reservations
            (id,subject_id,workspace_id,pool_id,cpu_millicores,memory_bytes,gpu_standard,gpu_premium,scratch_bytes,
             state,build_intent_id,build_id,spec_revision,extra_gpu_cards,created_at,expires_at,released_at)
            VALUES ($1,$2,$3,'gpu-standard',1000,1073741824,2,0,0,'RELEASED',$4,$5,$6,1,now(),now()+interval '1 hour',now())`,
			reservation, user, id, uuid.New(), build, resRevision)
		if err != nil {
			t.Fatal(err)
		}
		_, err = st.Pool().Exec(ctx, `INSERT INTO workspace_bindings
            (workspace_id,coder_user_id,template_id,template_version_id,namespace,pool_id,cpu_millicores,
             memory_bytes,gpu_standard,gpu_premium,scratch_bytes,reservation_id,registered_at,spec_revision,build_id)
            VALUES ($1,$2,$3,$4,$5,'gpu-standard',1000,1073741824,2,0,0,$6,now(),$7,$8)`,
			id, user, uuid.New(), uuid.New(), "coder-u-"+user.String(), reservation, revision, build)
		if err != nil {
			t.Fatal(err)
		}
		return build, reservation
	}
	active, changed, inconsistent, absent := uuid.New(), uuid.New(), uuid.New(), uuid.New()
	add(active, owner, 1, 1)
	latest, resID := add(active, owner, 2, 2)
	add(changed, owner, 1, 1)
	add(changed, other, 2, 2)
	add(inconsistent, owner, 1, 2)
	records, err := st.WorkspacePage(ctx, owner, []uuid.UUID{active, active, changed, inconsistent, absent}, now)
	if err != nil {
		t.Fatal(err)
	}
	if len(records) != 2 || records[changed].Binding.BuildID != nil || records[absent].Lease != nil {
		t.Fatal("foreign or missing workspace returned")
	}
	if records[inconsistent].Binding.BuildID == nil || records[inconsistent].Lease != nil {
		t.Fatal("wrong revision supplied a lease")
	}
	direct, err := st.GetBinding(ctx, active)
	if err != nil || direct == nil || direct.BuildID == nil || *direct.BuildID != latest {
		t.Fatal("incorrect direct binding", err)
	}
	row := records[active]
	if row.Binding.SpecRevision != 2 || row.Binding.BuildID == nil || *row.Binding.BuildID != latest ||
		row.Lease == nil || row.Lease.ReservationID != resID || row.Lease.State != "released" || row.Lease.BaseCards != 1 || row.Lease.Cards != 1 {
		t.Fatal("incorrect latest record")
	}
	if _, err := st.GetBinding(ctx, absent); !errors.Is(err, store.ErrNotFound) {
		t.Fatal("lost not-found result")
	}
	if _, err := st.WorkspacePage(ctx, uuid.Nil, []uuid.UUID{active}, now); err == nil {
		t.Fatal("missing owner")
	}
	if _, err := st.WorkspacePage(ctx, owner, make([]uuid.UUID, 101), now); err == nil {
		t.Fatal("unbounded derived page")
	}
}
