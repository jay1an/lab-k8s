package store_test

import (
	"context"
	"encoding/json"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func TestR41FDecideAllowsBaseCardWithoutGrant(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	admin, gpuTpl := uuid.New(), uuid.UUID{}
	_, gpuTpl, _ = seedPools(t, st)
	if _, err := st.EnsureSubject(ctx, admin, "r41f-admin", ""); err != nil {
		t.Fatal(err)
	}
	now := time.Now().UTC()
	labels, devs := r35Good(now, 4)
	if _, err := st.RefreshGPUFromSnapshot(ctx, r35Snapshot(now, labels, devs), now); err != nil {
		t.Fatal(err)
	}
	u := uuid.New()
	if _, err := st.EnsureSubject(ctx, u, "r41f-member", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := st.Pool().Exec(ctx, `UPDATE budgets SET gpu_standard=1,max_workspaces=4 WHERE coder_user_id=$1`, u); err != nil {
		t.Fatal(err)
	}
	readyHome(t, st, u)
	ws := uuid.New()
	gpu := model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30, GPUStandard: 1, GPUTypeID: "tesla-t4-16gb"}
	res, d := admitFull(t, st, u, ws, gpuTpl, gpu, uuid.New(), "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	if err := st.UpsertNamespaceStatus(ctx, model.NamespaceStatusRow{CoderUserID: u, Namespace: model.NamespaceFor(u), Ready: true, Applied: 1, Revision: 1}, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	var selector []byte
	var visible, nominal int64
	var whole, mixed bool
	if err := st.Pool().QueryRow(ctx, `SELECT node_selector,visible_memory_bytes,nominal_memory_bytes,whole_card,mixed_card_node FROM gpu_types WHERE type_id=$1`, gpu.GPUTypeID).Scan(&selector, &visible, &nominal, &whole, &mixed); err != nil {
		t.Fatal(err)
	}
	var sel map[string]string
	if err := json.Unmarshal(selector, &sel); err != nil {
		t.Fatal(err)
	}
	if _, err := st.RegisterBindingRevision(ctx, model.WorkspaceBinding{WorkspaceID: ws, CoderUserID: u,
		TemplateID: gpuTpl, TemplateVersionID: uuid.New(), Namespace: model.NamespaceFor(u), Pool: model.PoolGPUStandard,
		Spec: gpu, ReservationID: res.ID, BuildID: res.BuildID, RegisteredAt: time.Now().UTC(), SpecRevision: res.SpecRevision,
		GPUNodeSelector: sel, GPUVisibleMemoryBytes: visible, GPUNominalMemoryBytes: nominal, GPUWholeCard: whole, GPUMixedCardNode: mixed}); err != nil {
		t.Fatal(err)
	}
	dec, err := st.Decide(ctx, store.DecideInput{SubjectID: u, WorkspaceID: ws, BuildID: *res.BuildID,
		ReservationID: res.ID, SpecRevision: res.SpecRevision, Namespace: model.NamespaceFor(u),
		Pool: model.PoolGPUStandard, CPUMillicores: 1000, MemoryBytes: 1 << 30, GPUs: 1, Now: time.Now().UTC()})
	if err != nil {
		t.Fatal(err)
	}
	if !dec.Allow || dec.Constraints.MaxGPU != 1 {
		t.Fatalf("decide base: allow=%v max=%d reason=%s", dec.Allow, dec.Constraints.MaxGPU, dec.Reason)
	}
}
