package store_test

import (
	"context"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func TestR50ExchangeDecisionConstraintsAndRevision(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	now := time.Now().UTC()
	cpuTpl, _, _ := seedPools(t, st)
	u := exchangeUser(t, st, 31031)
	storage := "dddddddddddddddddddddddddddddddd"
	if _, err := st.ImportExchangeBinding(ctx, exchangeInput(u, storage, "nc-d", "https://idp.example.invalid/realms/lab", "sub-d", 31031, true, true), uuid.New(), now); err != nil {
		t.Fatal(err)
	}
	if err := st.UpsertNamespaceStatus(ctx, model.NamespaceStatusRow{CoderUserID: u, Namespace: model.NamespaceFor(u), Ready: true, Applied: 1, Revision: 1}, now); err != nil {
		t.Fatal(err)
	}
	ws := uuid.New()
	spec := model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30}
	res, _ := admitFull(t, st, u, ws, cpuTpl, spec, uuid.New(), "create")
	if _, err := st.RegisterBindingRevision(ctx, model.WorkspaceBinding{WorkspaceID: ws, CoderUserID: u, TemplateID: cpuTpl, TemplateVersionID: uuid.New(), Namespace: model.NamespaceFor(u), Pool: model.PoolCPU, Spec: spec, ReservationID: res.ID, BuildID: res.BuildID, RegisteredAt: now, SpecRevision: res.SpecRevision}); err != nil {
		t.Fatal(err)
	}
	dec, err := st.Decide(ctx, store.DecideInput{SubjectID: u, WorkspaceID: ws, BuildID: *res.BuildID, ReservationID: res.ID, SpecRevision: res.SpecRevision, Namespace: model.NamespaceFor(u), Pool: model.PoolCPU, CPUMillicores: 1000, MemoryBytes: 1 << 30, Now: now})
	if err != nil {
		t.Fatal(err)
	}
	if !dec.Allow || dec.Constraints.Exchange == nil || dec.Constraints.Exchange.Phase != "pending" || dec.Constraints.Exchange.StorageID != storage {
		t.Fatalf("decision exchange: allow=%v ex=%+v reason=%s", dec.Allow, dec.Constraints.Exchange, dec.Reason)
	}
	ds, err := st.DesiredStateSnapshot(ctx)
	if err != nil {
		t.Fatal(err)
	}
	for _, row := range ds.Users {
		if row.UserID == u && (row.Exchange == nil || row.Exchange.Phase != "pending") {
			t.Fatalf("desired exchange: %+v", row.Exchange)
		}
	}
}
