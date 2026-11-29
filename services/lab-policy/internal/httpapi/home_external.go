package httpapi

import (
	"context"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
)

func (s *Server) attachStorageLocation(ctx context.Context, owner uuid.UUID, home *model.Home, view *PublicHome) {
	kind := home.BackendKind
	if kind == "" {
		kind = "nfs"
	}
	loc, err := s.Store.GetHomeStorageLocation(ctx, owner, home.VolumeName)
	if err != nil {
		view.StorageLocation = &PublicStorageLocation{Status: "unavailable", Kind: kind, Nodes: []PublicStorageNode{}}
		return
	}
	status := "fresh"
	if s.now().UTC().Sub(loc.ObservedAt) > 120*time.Second {
		status = "stale"
	}
	observed := loc.ObservedAt.UTC().Format(time.RFC3339)
	nodes := make([]PublicStorageNode, 0, len(loc.Nodes))
	for _, n := range loc.Nodes {
		nodes = append(nodes, PublicStorageNode{Name: n.Name, DiskPath: n.DiskPath})
	}
	view.StorageLocation = &PublicStorageLocation{Status: status, Kind: loc.Kind, Nodes: nodes, ObservedAt: &observed}
}

func (s *Server) attachHomeUsage(ctx context.Context, owner uuid.UUID, home *model.Home, view *PublicHome) {
	o, err := s.Store.GetHomeUsageObservation(ctx, owner, home.VolumeName)
	if err != nil || o.BackendKind != "nfs" {
		return
	}
	used := o.UsedBytes
	status := "fresh"
	if s.now().UTC().Sub(o.ObservedAt) > 120*time.Second {
		status = "stale"
	}
	observed := o.ObservedAt.UTC().Format(time.RFC3339)
	view.Quota.UsedBytes = &used
	view.Quota.UsageStatus = status
	view.Quota.UsageObservedAt = &observed
	view.Quota.UsageSource = o.Source
}
