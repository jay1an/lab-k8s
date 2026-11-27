package store_test

import (
	"context"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/store"
)

func TestHomeDiskObservationMonotonicAndIsolated(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	owner, other := uuid.New(), uuid.New()
	for _, u := range []uuid.UUID{owner, other} {
		if _, err := st.EnsureSubject(ctx, u, "d-"+u.String()[:8], ""); err != nil {
			t.Fatal(err)
		}
	}
	base := time.Date(2026, 11, 27, 10, 0, 0, 0, time.UTC)
	obs := func(u uuid.UUID, vol string, used int64, at time.Time) store.HomeDiskObservation {
		return store.HomeDiskObservation{OwnerID: u, VolumeName: vol, TotalBytes: 1000, UsedBytes: used,
			AvailableBytes: 1000 - used, ObservedAt: at, Source: "coder_agent"}
	}
	if err := st.SaveHomeDiskObservation(ctx, obs(owner, "pvc-a", 100, base), base.Add(time.Second)); err != nil {
		t.Fatal(err)
	}
	if err := st.SaveHomeDiskObservation(ctx, obs(owner, "pvc-a", 900, base.Add(-time.Minute)), base.Add(2*time.Second)); err != nil {
		t.Fatal(err)
	}
	got, err := st.LatestHomeDiskObservation(ctx, owner, "pvc-a")
	if err != nil {
		t.Fatal(err)
	}
	if got.UsedBytes != 100 || !got.ObservedAt.Equal(base) {
		t.Fatalf("out-of-order overwrite: %+v", got)
	}
	if err := st.SaveHomeDiskObservation(ctx, obs(owner, "pvc-a", 200, base.Add(time.Minute)), base.Add(3*time.Second)); err != nil {
		t.Fatal(err)
	}
	got, _ = st.LatestHomeDiskObservation(ctx, owner, "pvc-a")
	if got.UsedBytes != 200 {
		t.Fatalf("newer not saved: %+v", got)
	}
	if _, err := st.LatestHomeDiskObservation(ctx, other, "pvc-a"); err == nil {
		t.Fatal("cross-owner observation leaked")
	}
	if err := st.SaveHomeDiskObservation(ctx, obs(owner, "pvc-b", 300, base), base.Add(time.Second)); err != nil {
		t.Fatal(err)
	}
	if _, err := st.LatestHomeDiskObservation(ctx, owner, "pvc-a"); err != nil {
		t.Fatal(err)
	}
	got, _ = st.LatestHomeDiskObservation(ctx, owner, "pvc-b")
	if got.UsedBytes != 300 {
		t.Fatalf("volume isolation: %+v", got)
	}
}
