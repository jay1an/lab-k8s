package store_test

import (
	"context"
	"reflect"
	"sync"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func singleGPUAdmission(t *testing.T, st *store.PG) store.AdmitInput {
	t.Helper()
	ctx := t.Context()
	_, tpl, _ := seedPools(t, st)
	admin := uuid.New()
	if _, err := st.EnsureSubject(ctx, admin, "binding-admin", ""); err != nil {
		t.Fatal(err)
	}
	const gpuType = "test-t4-16gb"
	owner := gpuUserWithGrant(t, st, admin, 1, gpuType)
	in := store.AdmitInput{SubjectID: owner, WorkspaceID: uuid.New(), WorkspaceName: "train",
		TemplateID: tpl, TemplateVersionID: uuid.New(), BuildID: uuid.New(), BuildIntentID: uuid.New(),
		Spec:       model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30, GPUStandard: 1, GPUTypeID: gpuType},
		Transition: "create", Now: time.Now().UTC()}

	// One lab card is available and the other is already occupied outside the platform.
	if _, err := st.Pool().Exec(ctx, "UPDATE gpu_types SET total=2,external_occupied=1,available=1 WHERE type_id=$1", gpuType); err != nil {
		t.Fatal(err)
	}
	return in
}

func TestAdmitWorkspaceAtomicReplay(t *testing.T) {
	ctx, cancel := context.WithTimeout(t.Context(), 10*time.Second)
	defer cancel()
	st := newStore(t)
	in := singleGPUAdmission(t, st)
	owner, gpuType := in.SubjectID, in.Spec.GPUTypeID
	run := func(sql string) {
		t.Helper()
		if _, err := st.Pool().Exec(ctx, sql); err != nil {
			t.Fatal(err)
		}
	}
	check := func(want int) {
		t.Helper()
		var remaining, reservations, bindings, audits int
		if err := st.Pool().QueryRow(ctx, `SELECT available,
            (SELECT count(*) FROM reservations WHERE workspace_id=$1),
            (SELECT count(*) FROM workspace_bindings WHERE workspace_id=$1),
            (SELECT count(*) FROM audit_events WHERE workspace_id=$1 AND action IN ('binding.register','reservation.create'))
            FROM gpu_types WHERE type_id=$2`, in.WorkspaceID, gpuType).Scan(&remaining, &reservations, &bindings, &audits); err != nil {
			t.Fatal(err)
		}
		account, err := st.GetAccount(ctx, owner)
		if err != nil {
			t.Fatal(err)
		}
		if remaining != 1-want || reservations != want || bindings != want || audits != 2*want || account.Reserved.GPUStandard != int64(want) || account.Reserved.CPUMillicores != int64(want)*1000 {
			t.Fatalf("want %d committed operation(s), got cards left %d, reservations %d, bindings %d, audits %d, reserved %+v", want, remaining, reservations, bindings, audits, account.Reserved)
		}
	}
	missing := &store.WorkspaceImage{ID: uuid.New(), InScope: func(*model.PersonalImage) bool { return true }}
	if _, _, err := st.AdmitWorkspace(ctx, in, missing); err == nil {
		t.Fatal("missing image accepted")
	}
	check(0)

	// Fail the last write. Capacity and intent should be immediately reusable
	// without a recovery call, a second transaction or a timeout.
	run(`ALTER TABLE audit_events ADD CONSTRAINT simulate_unavailable CHECK(action <> 'binding.register')`)
	if _, _, err := st.AdmitWorkspace(ctx, in, nil); err == nil {
		t.Fatal("audit failure ignored")
	}
	check(0)
	run(`ALTER TABLE audit_events DROP CONSTRAINT simulate_unavailable`)

	var wg sync.WaitGroup
	for range 12 {
		wg.Go(func() {
			result, d, err := st.AdmitWorkspace(ctx, in, nil)
			if err != nil || !d.Allow || result == nil || result.Binding.GPUNodeSelector["lab.example/gpu-model"] != "Tesla-T4" || result.Reservation.ID != result.Binding.ReservationID {
				t.Errorf("admission err=%v decision=%v result=%+v", err, d.Err, result)
			}
		})
	}
	wg.Wait()
	check(1)
	stored, err := st.GetBinding(ctx, in.WorkspaceID)
	if err != nil {
		t.Fatal(err)
	}
	run(`UPDATE gpu_types SET node_selector='{}',node_selectors_verified=false WHERE type_id='test-t4-16gb'`)
	// A failed retry must not cancel another request's success.
	if _, _, err := st.AdmitWorkspace(ctx, in, missing); err == nil {
		t.Fatal("image missing during replay")
	}
	check(1)
	retry, d, err := singleConnection(t, st).AdmitWorkspace(ctx, in, nil)
	if err != nil || !d.Allow || !reflect.DeepEqual(stored, retry.Binding) {
		t.Fatalf("lost first binding: %v %v", err, d.Err)
	}
	check(1)
	run(`UPDATE subjects SET status='suspended' WHERE username LIKE 'gpu-%'`)
	if retry, d, err := st.AdmitWorkspace(ctx, in, nil); err != nil || d.Allow || retry != nil || d.Err == nil || d.Err.Code != model.CodeAccessDenied {
		t.Fatalf("replay after suspension: %v %+v", err, d)
	}
	check(1)
}
