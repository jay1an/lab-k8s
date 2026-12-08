package store_test

import (
	"context"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/store"
)

func TestR41ExpiredExtraLeaseDropsRuntimeQuota(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	admin, gpuTpl := uuid.New(), uuid.UUID{}
	_, gpuTpl, _ = seedPools(t, st)
	if _, err := st.EnsureSubject(ctx, admin, "r41x-admin", ""); err != nil {
		t.Fatal(err)
	}
	u, g := r41ExtraGrant(t, st, admin, gpuTpl, 1, 2)
	snap, err := st.DesiredStateSnapshot(ctx)
	if err != nil {
		t.Fatal(err)
	}
	quota := func(s *store.DesiredState) int {
		for _, x := range s.Users {
			if x.UserID == u {
				return int(x.Quota.GPUStandard)
			}
		}
		return -1
	}
	if got := quota(snap); got != 3 {
		t.Fatalf("active extra quota=%d", got)
	}
	if _, err := st.Pool().Exec(ctx, `UPDATE grants SET valid_from=now()-interval '2 hour', valid_until=now()-interval '1 hour' WHERE id=$1`, g.ID); err != nil {
		t.Fatal(err)
	}
	snap, err = st.DesiredStateSnapshot(ctx)
	if err != nil {
		t.Fatal(err)
	}
	if got := quota(snap); got != 1 {
		t.Fatalf("expired extra quota=%d", got)
	}
}
