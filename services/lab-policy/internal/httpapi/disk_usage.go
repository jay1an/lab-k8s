package httpapi

import (
	"context"
	"encoding/json"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

type diskUsageMetadata struct {
	SchemaVersion  int    `json:"schema_version"`
	OwnerID        string `json:"owner_id"`
	WorkspaceID    string `json:"workspace_id"`
	VolumeName     string `json:"volume_name"`
	TotalBytes     *int64 `json:"total_bytes"`
	UsedBytes      *int64 `json:"used_bytes"`
	AvailableBytes *int64 `json:"available_bytes"`
}

// The template reports disk use every minute. Reuse a recent sample on
// adjacent /me and /me/home reads, without changing its collection time.
const diskSampleReuse = 30 * time.Second

func (s *Server) homeDiskUsage(ctx context.Context, owner uuid.UUID, home *model.Home) *PublicDiskUsage {
	if home == nil || home.VolumeName == "" || owner == uuid.Nil {
		return diskUsageView(nil, time.Time{})
	}
	now := s.now().UTC()
	mounted := homeReading(s.diskFile(), home, owner, now)
	if mounted != nil && mounted.Status == "fresh" {
		return mounted
	}
	var current *store.HomeDiskObservation
	if s.Store != nil {
		// Read before contacting Coder: even a timed-out request can still
		// show the last sample for this specific owner and volume.
		current, _ = s.Store.LatestHomeDiskObservation(ctx, owner, home.VolumeName)
		if current != nil && !current.ObservedAt.After(now) && now.Sub(current.ObservedAt) < diskSampleReuse {
			return diskUsageView(current, now)
		}
	}
	fresh := s.collectDiskUsage(ctx, owner, home.VolumeName, now)
	if fresh == nil || current != nil && !fresh.ObservedAt.After(current.ObservedAt) {
		return preferRecent(mounted, current, now)
	}
	if s.Store != nil {
		_ = s.Store.SaveHomeDiskObservation(ctx, *fresh, now)
	}
	return preferRecent(mounted, fresh, now)
}

func preferRecent(mounted *PublicDiskUsage, agent *store.HomeDiskObservation, now time.Time) *PublicDiskUsage {
	if mounted != nil && mounted.ObservedAt != nil {
		at, err := time.Parse(time.RFC3339, *mounted.ObservedAt)
		if err == nil && (agent == nil || at.After(agent.ObservedAt)) {
			return mounted
		}
	}
	return diskUsageView(agent, now)
}

func diskUsageView(obs *store.HomeDiskObservation, now time.Time) *PublicDiskUsage {
	if obs == nil {
		return &PublicDiskUsage{Status: "unavailable", Source: "coder_agent"}
	}
	status := "fresh"
	if now.Sub(obs.ObservedAt) > 120*time.Second {
		status = "stale"
	}
	observed := obs.ObservedAt.UTC().Format(time.RFC3339)
	return &PublicDiskUsage{Status: status, TotalBytes: &obs.TotalBytes, UsedBytes: &obs.UsedBytes,
		AvailableBytes: &obs.AvailableBytes, ObservedAt: &observed, Source: "coder_agent"}
}

func (s *Server) collectDiskUsage(ctx context.Context, owner uuid.UUID, volume string, now time.Time) *store.HomeDiskObservation {
	meta, ok := s.Workspaces.(AgentMetadataReader)
	if !ok {
		return nil
	}
	collectCtx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	raw, err := s.Workspaces.ListOwn(collectCtx, owner, 100, "")
	if err != nil {
		return nil
	}
	var list workspaceList
	if json.Unmarshal(raw, &list) != nil || len(list.Items) > 100 {
		return nil
	}
	var best *store.HomeDiskObservation
	for _, ws := range diskCandidates(list.Items, owner) {
		if collectCtx.Err() != nil {
			break
		}
		body, err := meta.AgentMetadataOwn(collectCtx, owner, ws)
		if err != nil {
			continue
		}
		sample := diskSample(body, owner, ws, volume, now)
		if sample != nil && (best == nil || sample.ObservedAt.After(best.ObservedAt)) {
			best = sample
		}
	}
	return best
}

// Coder can return stopped workspaces ahead of running ones. The budget
// counts eligible agents only. Older readers supply just IDs, so keep
// them as lower-priority candidates. AgentMetadataOwn rechecks ownership.
func diskCandidates(items []workspaceSummary, owner uuid.UUID) []uuid.UUID {
	const limit = 20
	var connected, other []uuid.UUID
	seen := make(map[uuid.UUID]bool, len(items))
	for _, item := range items {
		if item.ID == uuid.Nil || seen[item.ID] || item.OwnerID != uuid.Nil && item.OwnerID != owner {
			continue
		}
		switch item.Status {
		case "stopped", "failed", "deleting", "deleted":
			continue
		}
		seen[item.ID] = true
		if item.Status == "running" && item.AgentStatus == "connected" {
			connected = append(connected, item.ID)
		} else {
			other = append(other, item.ID)
		}
	}
	ordered := append(connected, other...)
	return ordered[:min(limit, len(ordered))]
}

func diskSample(body json.RawMessage, owner, ws uuid.UUID, volume string, now time.Time) *store.HomeDiskObservation {
	value, collected, ok := findAgentMetadata(body, "personal_disk_usage_v1")
	if !ok {
		return nil
	}
	var d diskUsageMetadata
	if json.Unmarshal([]byte(value), &d) != nil || d.SchemaVersion != 1 || d.OwnerID != owner.String() ||
		d.WorkspaceID != ws.String() || d.VolumeName != volume {
		return nil
	}
	if d.TotalBytes == nil || d.UsedBytes == nil || d.AvailableBytes == nil {
		return nil
	}
	total, used, avail := *d.TotalBytes, *d.UsedBytes, *d.AvailableBytes
	if total <= 0 || total > maxSafeInteger || used < 0 || avail < 0 || used > total || avail > total || used+avail > total {
		return nil
	}
	at, err := time.Parse(time.RFC3339, collected)
	if err != nil || at.After(now.Add(2*time.Minute)) {
		return nil
	}
	return &store.HomeDiskObservation{OwnerID: owner, VolumeName: volume, TotalBytes: total,
		UsedBytes: used, AvailableBytes: avail, ObservedAt: at.UTC(), Source: "coder_agent"}
}
