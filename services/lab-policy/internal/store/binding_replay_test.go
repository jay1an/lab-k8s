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

func newGPUReservation(t *testing.T) (*store.PG, model.WorkspaceBinding) {
	t.Helper()
	st := newStore(t)
	_, template, _ := seedPools(t, st)
	admin, ws := uuid.New(), uuid.New()
	if _, err := st.EnsureSubject(t.Context(), admin, "replay-admin", ""); err != nil {
		t.Fatal(err)
	}
	const gpuType = "test-t4-16gb"
	owner := gpuUserWithGrant(t, st, admin, 1, gpuType)
	spec := model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30, GPUStandard: 1, GPUTypeID: gpuType}
	r, d := admitFull(t, st, owner, ws, template, spec, uuid.New(), "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	return st, model.WorkspaceBinding{
		WorkspaceID: ws, WorkspaceName: "myproject", CoderUserID: owner, TemplateID: template, TemplateVersionID: uuid.New(),
		Namespace: model.NamespaceFor(owner), Pool: r.Pool, Spec: r.Spec, ReservationID: r.ID, BuildID: r.BuildID, SpecRevision: r.SpecRevision,
		RegisteredAt: time.Now().UTC(), GPUWholeCard: true, GPUVisibleMemoryBytes: 15 << 30, GPUNominalMemoryBytes: 16 << 30,
		GPUNodeSelector: map[string]string{"lab.example/gpu-model": "Tesla-T4"},
	}
}

func TestBindingReplayKeepsFirstDeviceAndName(t *testing.T) {
	st, b := newGPUReservation(t)
	ctx := t.Context()
	if _, err := st.RegisterBindingRevision(ctx, b); err != nil {
		t.Fatal(err)
	}
	want, err := st.GetBinding(ctx, b.WorkspaceID)
	if err != nil {
		t.Fatal(err)
	}
	if want.WorkspaceName != "myproject" || !want.GPUWholeCard || want.GPUVisibleMemoryBytes != 15<<30 || want.GPUNominalMemoryBytes != 16<<30 || want.GPUNodeSelector["lab.example/gpu-model"] != "Tesla-T4" {
		t.Fatal("incomplete first snapshot", want)
	}
	if _, err := st.Pool().Exec(ctx, `UPDATE gpu_types SET node_selector='{}'::jsonb WHERE type_id=$1`, b.Spec.GPUTypeID); err != nil {
		t.Fatal(err)
	}
	b.WorkspaceName = "renamed"
	b.GPUNodeSelector = nil
	b.GPUWholeCard = false
	b.RegisteredAt = b.RegisteredAt.Add(time.Minute)
	got, err := st.RegisterBindingRevision(ctx, b)
	if err != nil || !reflect.DeepEqual(want, got) {
		t.Fatalf("incomplete replay err=%v first=%+v replay=%+v", err, want, got)
	}
}

func TestBindingReplayParallelRegistration(t *testing.T) {
	st, b := newGPUReservation(t)
	ctx, cancel := context.WithTimeout(t.Context(), 8*time.Second)
	defer cancel()
	// Force the first insert to pause. Another request must wait for that
	// reservation or attempt the same insert before the barrier is released.
	barrier, err := st.Pool().Begin(ctx)
	if err != nil {
		t.Fatal(err)
	}
	defer barrier.Rollback(context.Background())
	if _, err := barrier.Exec(ctx, `LOCK TABLE workspace_bindings IN SHARE MODE`); err != nil {
		t.Fatal(err)
	}
	const n = 12
	start := make(chan struct{})
	results := [n]*model.WorkspaceBinding{}
	errors := [n]error{}
	var wg sync.WaitGroup
	for i := range n {
		wg.Go(func() {
			<-start
			results[i], errors[i] = st.RegisterBindingRevision(ctx, b)
		})
	}
	close(start)
	for {
		var blocked int
		err = barrier.QueryRow(ctx, `SELECT count(DISTINCT waiting.pid) FROM pg_locks waiting
            JOIN pg_locks held ON held.pid=waiting.pid
            WHERE NOT waiting.granted AND held.relation IN ('subjects'::regclass,'workspace_bindings'::regclass)`).Scan(&blocked)
		if err != nil {
			t.Fatal(err)
		}
		if blocked >= 2 {
			break
		}
		time.Sleep(time.Millisecond)
	}
	if err := barrier.Commit(ctx); err != nil {
		t.Fatal(err)
	}
	wg.Wait()
	want, err := st.GetBinding(ctx, b.WorkspaceID)
	if err != nil {
		t.Fatal(err)
	}
	for i, got := range results {
		if errors[i] != nil {
			t.Errorf("registration %d: %v", i, errors[i])
		} else if !reflect.DeepEqual(want, got) {
			t.Errorf("registration %d did not return stored fields", i)
		}
	}
	var count int
	if err := st.Pool().QueryRow(ctx, `SELECT count(*) FROM workspace_bindings WHERE workspace_id=$1`, b.WorkspaceID).Scan(&count); err != nil || count != 1 {
		t.Fatalf("bindings=%d err=%v", count, err)
	}
	if err := st.Pool().QueryRow(ctx, `SELECT count(*) FROM audit_events WHERE workspace_id=$1 AND action='binding.register'`, b.WorkspaceID).Scan(&count); err != nil || count != 1 {
		t.Fatalf("audit events=%d err=%v", count, err)
	}
}
