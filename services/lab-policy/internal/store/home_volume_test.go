package store_test

import (
	"sync"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

type homeLease struct {
	task     *model.StorageTask
	uid, gid int
	at       time.Time
}

func pendingHome(t *testing.T, st *store.PG) homeLease {
	t.Helper()
	ctx := t.Context()
	owner, actor := uuid.New(), uuid.New()
	name := "new-" + owner.String()[:8]
	now := time.Now().UTC()
	if err := st.BootstrapAdmin(ctx, actor, "manager-"+actor.String()[:8]); err != nil {
		t.Fatal(err)
	}
	if _, err := st.EnsureSubject(ctx, owner, name, ""); err != nil {
		t.Fatal(err)
	}
	if _, err := st.EnrollStudent(ctx, owner, actor, name, "starter", now); err != nil {
		t.Fatal(err)
	}
	storageReadyNamespace(t, st, owner, now)
	identity, err := st.GetHomeIdentity(ctx, owner)
	if err != nil {
		t.Fatal(err)
	}
	task, err := st.ClaimStorageTaskKind(ctx, "worker-1", "longhorn", now)
	if err != nil || task == nil || task.CoderUserID != owner {
		t.Fatalf("claim: %v", err)
	}
	return homeLease{task, identity.UID, identity.GID, now}
}

func (h homeLease) initialize(t *testing.T, st *store.PG, pvc string) error {
	task := h.task
	_, err := st.ReportHomeInit(t.Context(), task.TaskID.String(), task.CoderUserID.String(), task.Attempt,
		task.LeaseID.String(), pvc, &h.uid, &h.gid, h.at)
	return err
}

func (h homeLease) confirm(t *testing.T, st *store.PG, pvc, pv string) error {
	task := h.task
	report := storageReport(task.CoderUserID, task.TaskID, task.Attempt, task.LeaseID, pv, "READY")
	report.UID, report.GID = &h.uid, &h.gid
	report.BackendKind, report.Enforce = "longhorn", "longhorn"
	report.ProjectID, report.ExportVerified, report.ExportState = nil, nil, ""
	report.HardLimitBytes = &task.QuotaBytes
	report.Longhorn = &model.LonghornReport{StorageClass: "lab-home-longhorn", CSIDriver: "driver.longhorn.io",
		PVCUID: pvc, PVName: pv, AccessMode: "RWX", Bound: true, CapacityBytes: task.QuotaBytes}
	_, err := st.ReportStorageTask(t.Context(), task.TaskID, report, h.at)
	return err
}

func TestHomeAndExchangeClaimsCannotOverlap(t *testing.T) {
	for _, kind := range []string{"claim", "volume", "retained", "invalid"} {
		t.Run(kind, func(t *testing.T) {
			st := newStore(t)
			ctx := t.Context()
			obs := pendingExchange(t, st, 31085)
			if _, err := st.RecordExchangeObservation(ctx, obs, time.Now()); err != nil {
				t.Fatal(err)
			}
			home := pendingHome(t, st)
			if kind == "retained" {
				if _, err := st.RevokeExchange(ctx, obs.StorageID, uuid.New(), time.Now()); err != nil {
					t.Fatal(err)
				}
				if _, err := st.RestoreExchange(ctx, obs.StorageID, uuid.New(), time.Now()); err != nil {
					t.Fatal(err)
				}
			}
			switch kind {
			case "invalid":
				for _, bad := range []string{uuid.Nil.String(), "unassigned", " " + obs.PVCUID} {
					if home.initialize(t, st, bad) == nil {
						t.Fatalf("accepted invalid claim UID %q", bad)
					}
				}
			case "claim", "retained":
				if home.initialize(t, st, obs.PVCUID) == nil {
					t.Fatal("home reused exchange claim")
				}
			}
			pvc := uuid.NewString()
			if err := home.initialize(t, st, pvc); err != nil {
				t.Fatal(err)
			}
			if kind == "volume" && home.confirm(t, st, pvc, obs.VolumeHandle) == nil {
				t.Fatal("another disk with a different claim already owns the volume")
			}
			if err := home.confirm(t, st, pvc, "pvc-"+pvc); err != nil {
				t.Fatalf("valid retry failed: %v", err)
			}
		})
	}
}

func TestHomeAndExchangeConcurrentClaim(t *testing.T) {
	ctx := t.Context()
	st := newStore(t)
	obs := pendingExchange(t, st, 31086)
	home := pendingHome(t, st)
	var homeErr, exchangeErr error
	var wg sync.WaitGroup
	start := make(chan struct{})
	wg.Go(func() { <-start; homeErr = home.initialize(t, st, obs.PVCUID) })
	wg.Go(func() { <-start; _, exchangeErr = st.RecordExchangeObservation(ctx, obs, time.Now()) })
	close(start)
	wg.Wait()
	if (homeErr == nil) == (exchangeErr == nil) {
		t.Fatalf("home=%v exchange=%v", homeErr, exchangeErr)
	}
	if homeErr != nil {
		requireVolumeConflict(t, homeErr)
		if err := home.initialize(t, st, uuid.NewString()); err != nil {
			t.Fatal(err)
		}
	} else {
		requireVolumeConflict(t, exchangeErr)
		obs.PVCUID = uuid.NewString()
		obs.VolumeHandle = "pvc-" + obs.PVCUID
		if _, err := st.RecordExchangeObservation(ctx, obs, time.Now()); err != nil {
			t.Fatal(err)
		}
	}
}

func TestHomeAndExchangeOfOneMemberStaySeparate(t *testing.T) {
	ctx := t.Context()
	st := newStore(t)
	home := pendingHome(t, st)
	pvc := uuid.NewString()
	if err := home.initialize(t, st, pvc); err != nil {
		t.Fatal(err)
	}
	if err := home.confirm(t, st, pvc, "pvc-"+pvc); err != nil {
		t.Fatal(err)
	}
	obs := pendingExchangeFor(t, st, home.task.CoderUserID, home.uid)
	overlap := obs
	overlap.PVCUID, overlap.VolumeHandle = pvc, "pvc-"+pvc
	_, err := st.RecordExchangeObservation(ctx, overlap, time.Now())
	requireVolumeConflict(t, err)
	if _, err := st.RecordExchangeObservation(ctx, obs, time.Now()); err != nil {
		t.Fatal(err)
	}
}

func TestMigrationVolumeMustRemainFreeUntilSwitch(t *testing.T) {
	ctx := t.Context()
	st, owner, target := migrationMember(t)
	obs := pendingExchange(t, st, 31087)
	target.Volume = obs.VolumeHandle
	if _, err := st.BeginHomeMigration(ctx, owner, target, time.Now()); err != nil {
		t.Fatal(err)
	}
	if _, err := st.RecordExchangeObservation(ctx, obs, time.Now()); err != nil {
		t.Fatal(err)
	}
	_, err := st.SwitchHomeMigration(ctx, owner, target, time.Now())
	requireVolumeConflict(t, err)
	if _, err := st.AbortHomeMigration(ctx, owner, "other volume claimed", time.Now()); err != nil {
		t.Fatal(err)
	}
	_, err = st.BeginHomeMigration(ctx, owner, target, time.Now())
	requireVolumeConflict(t, err)
	if _, err := st.BeginHomeMigration(ctx, owner, r34TargetFor(owner), time.Now()); err != nil {
		t.Fatal(err)
	}
}

func TestTwoHomesCannotInitializeOrConfirmTheSameVolume(t *testing.T) {
	st := newStore(t)
	a, b := pendingHome(t, st), pendingHome(t, st)
	first, second := uuid.NewString(), uuid.NewString()
	if err := a.initialize(t, st, first); err != nil {
		t.Fatal(err)
	}
	requireVolumeConflict(t, b.initialize(t, st, first))
	if err := b.initialize(t, st, second); err != nil {
		t.Fatal(err)
	}
	if err := b.confirm(t, st, second, "pvc-"+second); err != nil {
		t.Fatal(err)
	}
	requireVolumeConflict(t, a.confirm(t, st, first, "pvc-"+second))
	if err := a.confirm(t, st, first, "pvc-"+first); err != nil {
		t.Fatal(err)
	}
}
