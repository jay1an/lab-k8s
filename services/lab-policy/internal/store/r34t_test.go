package store_test

import (
	"context"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func TestR34TActivePodsExactInstance(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	tpl, _, _ := seedPools(t, st)
	u := uuid.New()
	if _, err := st.EnsureSubject(ctx, u, "r34t", ""); err != nil {
		t.Fatal(err)
	}
	readyHome(t, st, u)
	ws := uuid.New()
	res, d := admitFull(t, st, u, ws, tpl, model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30}, uuid.New(), "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	if _, err := st.RegisterBindingRevision(ctx, model.WorkspaceBinding{WorkspaceID: ws, CoderUserID: u,
		TemplateID: tpl, TemplateVersionID: uuid.New(), Namespace: model.NamespaceFor(u), Pool: model.PoolCPU,
		Spec: model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30}, ReservationID: res.ID,
		BuildID: res.BuildID, RegisteredAt: time.Now().UTC()}); err != nil {
		t.Fatal(err)
	}
	now := time.Now().UTC()
	base := store.Observation{WorkspaceID: ws, CoderUserID: u, Namespace: model.NamespaceFor(u),
		BuildID: *res.BuildID, ReservationID: res.ID, SpecRevision: res.SpecRevision,
		Kind: "pod", CPU: 1000, Memory: 1 << 30, Source: "kubernetes", ScanID: uuid.New(), ListComplete: true, ObservedAt: now}
	run := base
	run.Name, run.ObjectUID, run.State = "ws-abc", "uid-running", "running"
	missing := base
	missing.Name, missing.ObjectUID, missing.State = "ws-old", "uid-missing", "missing"
	succeeded := base
	succeeded.Name, succeeded.ObjectUID, succeeded.State = "done", "uid-succeeded", "succeeded"
	if n, rej, _, err := st.RecordObservations(ctx, []store.Observation{run, missing, succeeded}); err != nil || n != 3 {
		t.Fatalf("observations: %d %v %v", n, rej, err)
	}
	q := store.ActivePodsQuery{WorkspaceID: ws, CoderUserID: u, Namespace: model.NamespaceFor(u),
		BuildID: *res.BuildID, ReservationID: res.ID, SpecRevision: res.SpecRevision}
	out, err := st.ActivePodIdentities(ctx, q)
	if err != nil {
		t.Fatal(err)
	}
	if len(out.Pods) != 1 || out.Pods[0].Name != "ws-abc" || out.Pods[0].UID != "uid-running" ||
		len(out.PodUIDs) != 1 || out.PodUIDs[0] != "uid-running" || out.ReservationState != "COMMITTED" {
		t.Fatalf("active pods: %+v", out)
	}
	if len(out.SucceededPods) != 1 || out.SucceededPods[0].UID != "uid-succeeded" {
		t.Fatal("lost the completed identity", out)
	}
	q.BuildID = uuid.New()
	if _, err := st.ActivePodIdentities(ctx, q); err == nil {
		t.Fatal("wrong build accepted")
	}
	q = store.ActivePodsQuery{WorkspaceID: ws, CoderUserID: uuid.New(), Namespace: model.NamespaceFor(u),
		BuildID: *res.BuildID, ReservationID: res.ID, SpecRevision: res.SpecRevision}
	if _, err := st.ActivePodIdentities(ctx, q); err == nil {
		t.Fatal("wrong owner accepted")
	}
	q.CoderUserID = u
	q.Namespace = "coder-u-other"
	if _, err := st.ActivePodIdentities(ctx, q); err == nil {
		t.Fatal("wrong namespace accepted")
	}
}
