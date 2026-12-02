package store_test

import (
	"context"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func r34Target() store.HomeMigrationTarget {
	return store.HomeMigrationTarget{Claim: "home-new", Volume: "lab-home-new",
		StorageClass: "lab-home-longhorn", CSIDriver: "driver.longhorn.io", DesiredBytes: 10 << 30}
}

func TestR34NFSHomeMigrationLifecycle(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	u := uuid.New()
	if _, err := st.EnsureSubject(ctx, u, "r34", ""); err != nil {
		t.Fatal(err)
	}
	readyHome(t, st, u)
	plan, err := st.PlanHomeMigration(ctx, u)
	if err != nil || plan["ready_to_begin"] != true {
		t.Fatalf("plan: %v %v", plan, err)
	}
	m, err := st.BeginHomeMigration(ctx, u, r34Target(), time.Now().UTC())
	if err != nil || m.State != "COPYING" {
		t.Fatalf("begin: %+v %v", m, err)
	}
	if ok, _ := st.HomeMigrationBlocksAdmit(ctx, u); !ok {
		t.Fatal("COPYING does not block admit")
	}
	old, _ := st.GetHome(ctx, u)
	if old.BackendKind != "nfs" || old.VolumeName == "" {
		t.Fatalf("old home changed during copy: %+v", old)
	}
	if _, err := st.BeginHomeMigration(ctx, u, r34Target(), time.Now().UTC()); err == nil {
		t.Fatal("second begin accepted")
	}
	h, err := st.SwitchHomeMigration(ctx, u, r34Target(), time.Now().UTC())
	if err != nil {
		t.Fatal(err)
	}
	if h.Status != model.HomeProvisioning || h.BackendKind != "longhorn" || h.VolumeName != "lab-home-new" ||
		h.Claim != "home-new" || h.StorageClass != "lab-home-longhorn" || h.CSIDriver != "driver.longhorn.io" ||
		h.UID == nil || *h.UID != 10001 || h.HardLimitBytes == nil || *h.HardLimitBytes != 10<<30 {
		t.Fatalf("switch: %+v", h)
	}
	if h.Status == model.HomeReady {
		t.Fatal("switch fabricated READY")
	}
	if _, err := st.SwitchHomeMigration(ctx, u, r34Target(), time.Now().UTC()); err == nil {
		t.Fatal("switch replay accepted")
	}
	// Before the new Home is READY, abort is a checkpointed restore to the old NFS.
	if m2, err := st.AbortHomeMigration(ctx, u, "switch report failed", time.Now().UTC()); err != nil || m2.State != "CANCELLED" {
		t.Fatalf("abort switch: %+v %v", m2, err)
	}
	restored, _ := st.GetHome(ctx, u)
	if restored.BackendKind != "nfs" || restored.Status != model.HomeReady || restored.VolumeName != old.VolumeName {
		t.Fatalf("restore: %+v", restored)
	}
}

func TestR34MigrationBusyAndAbort(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	u := uuid.New()
	if _, err := st.EnsureSubject(ctx, u, "r34b", ""); err != nil {
		t.Fatal(err)
	}
	readyHome(t, st, u)
	if _, err := st.Pool().Exec(ctx, `INSERT INTO reservations
		(id,subject_id,workspace_id,pool_id,cpu_millicores,memory_bytes,gpu_standard,gpu_premium,
		 scratch_bytes,state,build_intent_id,created_at,expires_at)
		VALUES ($1,$2,$3,'cpu',1000,1073741824,0,0,0,'COMMITTED',$4,now(),now()+interval '1 hour')`,
		uuid.New(), u, uuid.New(), uuid.New()); err != nil {
		t.Fatal(err)
	}
	if _, err := st.BeginHomeMigration(ctx, u, r34Target(), time.Now().UTC()); err == nil {
		t.Fatal("busy home began migration")
	}
	// Clear busy and abort a COPYING checkpoint; Home remains untouched.
	if _, err := st.Pool().Exec(ctx, `UPDATE reservations SET state='RELEASED',released_at=now() WHERE subject_id=$1`, u); err != nil {
		t.Fatal(err)
	}
	if _, err := st.BeginHomeMigration(ctx, u, r34Target(), time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	if _, err := st.AbortHomeMigration(ctx, u, "copy failed", time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	h, _ := st.GetHome(ctx, u)
	if h.BackendKind != "nfs" || h.Status != model.HomeReady {
		t.Fatalf("abort changed home: %+v", h)
	}
	if ok, _ := st.HomeMigrationBlocksAdmit(ctx, u); ok {
		t.Fatal("cancelled migration still blocks")
	}
}
