package httpapi

import (
	"context"
	"encoding/json"
	"slices"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/testdb"
)

func TestDiskCandidatesApplyBudgetToDistinctAgents(t *testing.T) {
	owner, connected := uuid.New(), uuid.New()
	var list []workspaceSummary
	for range 20 {
		list = append(list, workspaceSummary{ID: uuid.New(), OwnerID: owner, Status: "starting"})
	}
	list = append(list,
		workspaceSummary{ID: uuid.New(), OwnerID: uuid.New(), Status: "running", AgentStatus: "connected"},
		workspaceSummary{ID: connected, OwnerID: owner, Status: "running", AgentStatus: "connected"},
		workspaceSummary{ID: connected, OwnerID: owner, Status: "running", AgentStatus: "connected"})
	got := diskCandidates(list, owner)
	if len(got) != 20 || got[0] != connected || got[1] != list[0].ID || got[19] != list[18].ID {
		t.Fatalf("candidate order or sampling bound changed: %v", got)
	}
}

type diskReader struct {
	list     json.RawMessage
	lists    int
	calls    []uuid.UUID
	metadata map[uuid.UUID]json.RawMessage
}

func (d *diskReader) ListOwn(context.Context, uuid.UUID, int, string) (json.RawMessage, error) {
	d.lists++
	return d.list, nil
}
func (d *diskReader) ConnectionsOwn(context.Context, uuid.UUID, uuid.UUID) (json.RawMessage, error) {
	panic("disk reads must not fetch connection details")
}
func (d *diskReader) AgentMetadataOwn(_ context.Context, _ uuid.UUID, id uuid.UUID) (json.RawMessage, error) {
	d.calls = append(d.calls, id)
	return d.metadata[id], nil
}

func TestDiskUsageSelectsLiveAgentAndPreservesOriginalObservation(t *testing.T) {
	store := testdb.Open(t)
	owner, first, latest := uuid.New(), uuid.New(), uuid.New()
	ctx := t.Context()
	if _, err := store.EnsureSubject(ctx, owner, "alice", ""); err != nil {
		t.Fatal(err)
	}
	home := &model.Home{VolumeName: "volume-a"}
	observed := time.Date(2026, 11, 13, 12, 0, 0, 0, time.UTC)
	now := observed
	var list workspaceList
	for i := range 24 {
		list.Items = append(list.Items, workspaceSummary{ID: uuid.New(), OwnerID: owner, Status: []string{"stopped", "failed", "deleted", "deleting"}[i%4]})
	}
	for _, id := range []uuid.UUID{first, latest} {
		list.Items = append(list.Items, workspaceSummary{ID: id, OwnerID: owner, Status: "running", AgentStatus: "connected"})
	}
	metadata := func(id uuid.UUID, at time.Time, used int64) json.RawMessage {
		payload, _ := json.Marshal(map[string]any{
			"owner_id": owner, "workspace_id": id, "volume_name": "volume-a", "schema_version": 1,
			"total_bytes": 1000, "used_bytes": used, "available_bytes": 1000 - used,
		})
		raw, _ := json.Marshal([]any{map[string]any{"key": "personal_disk_usage_v1", "result": map[string]any{"value": string(payload), "collected_at": at}}})
		return raw
	}
	rows, _ := json.Marshal(list)
	reader := &diskReader{list: rows, metadata: map[uuid.UUID]json.RawMessage{
		first:  metadata(first, observed.Add(-time.Minute), 123),
		latest: metadata(latest, observed, 321),
	}}
	srv := Server{Store: store, Workspaces: reader, Now: func() time.Time { return now }}
	check := func(status string) {
		t.Helper()
		got := srv.homeDiskUsage(ctx, owner, home)
		if got.Status != status || got.UsedBytes == nil || *got.UsedBytes != 321 || got.ObservedAt == nil || *got.ObservedAt != observed.Format(time.RFC3339) {
			t.Fatalf("expected %s sample from most recent agent: %+v", status, got)
		}
	}
	check("fresh")
	now = observed.Add(29 * time.Second)
	check("fresh")
	if reader.lists != 1 || !slices.Equal(reader.calls, []uuid.UUID{first, latest}) {
		t.Fatalf("unexpected reads: %d lists, %v agents", reader.lists, reader.calls)
	}
	delete(reader.metadata, latest)
	now = observed.Add(30 * time.Second)
	check("fresh")
	if reader.lists != 2 {
		t.Fatal("old cached sample suppressed refresh")
	}
	reader.list = nil
	now = observed.Add(121 * time.Second)
	check("stale")
	home.VolumeName = "volume-b"
	if got := srv.homeDiskUsage(ctx, owner, home); got.Status != "unavailable" || got.UsedBytes != nil {
		t.Fatalf("observation leaked to replacement disk: %+v", got)
	}
}
