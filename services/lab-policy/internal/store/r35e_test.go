package store_test

import (
	"context"
	"encoding/json"
	"strconv"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
)

func TestR35EManagedGPUCardIsSubtractedOnce(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	if _, err := st.Pool().Exec(ctx, `UPDATE gpu_types SET observed_at=NULL`); err != nil {
		t.Fatal(err)
	}
	admin, gpuTpl := uuid.New(), uuid.UUID{}
	_, gpuTpl, _ = seedPools(t, st)
	if _, err := st.EnsureSubject(ctx, admin, "r35e-admin", ""); err != nil {
		t.Fatal(err)
	}
	now := time.Now().UTC()
	labels, devs := r35Good(now, 4)
	if _, err := st.RefreshGPUFromSnapshot(ctx, r35Snapshot(now, labels, devs), now); err != nil {
		t.Fatal(err)
	}
	u := gpuUserWithGrant(t, st, admin, gpuTpl, "tesla-t4-16gb")
	gpu := model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30, GPUStandard: 1, GPUTypeID: "tesla-t4-16gb"}
	ws := uuid.New()
	res, d := admitFull(t, st, u, ws, gpuTpl, gpu, uuid.New(), "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	if _, err := st.RegisterBindingRevision(ctx, model.WorkspaceBinding{WorkspaceID: ws, CoderUserID: u,
		TemplateID: gpuTpl, TemplateVersionID: uuid.New(), Namespace: model.NamespaceFor(u), Pool: model.PoolGPUStandard,
		Spec: gpu, ReservationID: res.ID, BuildID: res.BuildID, RegisteredAt: now}); err != nil {
		t.Fatal(err)
	}
	if _, err := st.CommitReservation(ctx, res.ID, *res.BuildID, ws, now.Add(time.Second)); err != nil {
		t.Fatal(err)
	}
	// One managed running card is both in node allocated=1 and COMMITTED: count once.
	at := now.Add(10 * time.Second)
	if _, err := st.RefreshGPUFromSnapshot(ctx, r35eWithPod(r35Snapshot(at, labels, devs), 1, ws, u, res.ID, *res.BuildID, res.SpecRevision), at); err != nil {
		t.Fatal(err)
	}
	gt, _ := st.GetGPUType(ctx, "tesla-t4-16gb")
	if gt.Available == nil || *gt.Available != 3 {
		t.Fatalf("managed card double counted: %+v", gt)
	}
	// An external workload adds one independent card: 4-1 managed-1 external=2.
	ext := r35Snapshot(at.Add(10*time.Second), labels, devs)
	var doc map[string]any
	if err := json.Unmarshal(ext, &doc); err != nil {
		t.Fatal(err)
	}
	ext = r35eWithPod(r35Snapshot(at.Add(10*time.Second), labels, devs), 2, ws, u, res.ID, *res.BuildID, res.SpecRevision)
	if _, err := st.RefreshGPUFromSnapshot(ctx, ext, at.Add(10*time.Second)); err != nil {
		t.Fatal(err)
	}
	gt, _ = st.GetGPUType(ctx, "tesla-t4-16gb")
	if gt.Available == nil || *gt.Available != 2 {
		t.Fatalf("external workload not counted: %+v", gt)
	}
	// Stop/release restores all four when node allocation is clear.
	// Capacity refresh only observes the reservation state; use a released row
	// for this isolated arithmetic fixture (the real stop/evidence path is covered
	// by Runtime/admission tests).
	if _, err := st.Pool().Exec(ctx, `UPDATE reservations SET state='RELEASED',release_reason='stopped',released_at=$2 WHERE id=$1`, res.ID, at.Add(20*time.Second)); err != nil {
		t.Fatal(err)
	}
	if _, err := st.RefreshGPUFromSnapshot(ctx, r35Snapshot(at.Add(20*time.Second), labels, devs), at.Add(20*time.Second)); err != nil {
		t.Fatal(err)
	}
	gt, _ = st.GetGPUType(ctx, "tesla-t4-16gb")
	if gt.Available == nil || *gt.Available != 4 {
		t.Fatalf("release did not restore capacity: %+v", gt)
	}

	// A RESERVED reservation without a Pod still occupies one card.
	u2 := gpuUserWithGrant(t, st, admin, gpuTpl, "tesla-t4-16gb")
	if _, d := admitFull(t, st, u2, uuid.New(), gpuTpl, gpu, uuid.New(), "create"); !d.Allow {
		t.Fatal(d.Err)
	}
	at2 := at.Add(30 * time.Second)
	if _, err := st.RefreshGPUFromSnapshot(ctx, r35Snapshot(at2, labels, devs), at2); err != nil {
		t.Fatal(err)
	}
	gt, _ = st.GetGPUType(ctx, "tesla-t4-16gb")
	if gt.Available == nil || *gt.Available != 3 {
		t.Fatalf("uncreated reservation did not consume: %+v", gt)
	}
}

func r35eWithPod(raw []byte, allocated int64, ws, user, resID, buildID uuid.UUID, revision int64) []byte {
	var doc map[string]any
	if err := json.Unmarshal(raw, &doc); err != nil {
		panic(err)
	}
	n := doc["nodes"].([]any)[0].(map[string]any)
	n["allocated"] = map[string]any{"gpu_cards": allocated}
	n["gpu_pods"] = []any{map[string]any{
		"node": n["name"], "pod_uid": "pod-managed-1", "namespace": model.NamespaceFor(user),
		"workspace_id": ws.String(), "build_id": buildID.String(), "reservation_id": resID.String(),
		"spec_revision": strconv.FormatInt(revision, 10), "gpu_cards": 1}}
	out, _ := json.Marshal(doc)
	return out
}
