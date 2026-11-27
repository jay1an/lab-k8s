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

func (s *Server) homeDiskUsage(ctx context.Context, owner uuid.UUID, home *model.Home) *PublicDiskUsage {
	unavailable := &PublicDiskUsage{Status: "unavailable", Source: "coder_agent"}
	if home == nil || home.VolumeName == "" {
		return unavailable
	}
	now := s.now().UTC()
	// Read the durable value before any upstream work. It remains the fallback
	// when the Agent source is missing, malformed, slow, or the request context
	// is exhausted by collection.
	persisted, persistedAt := s.persistedDiskUsage(ctx, owner, home.VolumeName, now)
	fallback := persisted
	if fallback == nil {
		fallback = unavailable
	}
	if s.Workspaces == nil {
		return fallback
	}
	meta, ok := s.Workspaces.(AgentMetadataReader)
	if !ok {
		return fallback
	}
	collectCtx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	raw, err := s.Workspaces.ListOwn(collectCtx, owner, 100, "")
	if err != nil {
		return fallback
	}
	var list struct {
		Items []struct {
			ID uuid.UUID `json:"id"`
		} `json:"items"`
	}
	if json.Unmarshal(raw, &list) != nil {
		return fallback
	}
	var best *PublicDiskUsage
	var bestAt time.Time
	candidates := 0
	for _, item := range list.Items {
		if item.ID == uuid.Nil || candidates >= 20 || collectCtx.Err() != nil {
			continue
		}
		candidates++
		body, err := meta.AgentMetadataOwn(collectCtx, owner, item.ID)
		if err != nil {
			continue
		}
		value, collected, ok := findAgentMetadata(body, "personal_disk_usage_v1")
		if !ok {
			continue
		}
		var d diskUsageMetadata
		if json.Unmarshal([]byte(value), &d) != nil {
			continue
		}
		if d.SchemaVersion != 1 || d.OwnerID != owner.String() || d.WorkspaceID != item.ID.String() || d.VolumeName != home.VolumeName {
			continue
		}
		if d.TotalBytes == nil || d.UsedBytes == nil || d.AvailableBytes == nil {
			continue
		}
		total, used, avail := *d.TotalBytes, *d.UsedBytes, *d.AvailableBytes
		const maxSafe = int64(9007199254740991)
		if total <= 0 || used < 0 || avail < 0 || total > maxSafe || used > maxSafe || avail > maxSafe ||
			used > total || avail > total || used+avail > total {
			continue
		}
		at, err := time.Parse(time.RFC3339, collected)
		if err != nil || at.After(now.Add(2*time.Minute)) {
			continue
		}
		status := "fresh"
		if now.Sub(at) > 120*time.Second {
			status = "stale"
		}
		observed := at.UTC().Format(time.RFC3339)
		candidate := &PublicDiskUsage{Status: status, TotalBytes: &total, UsedBytes: &used,
			AvailableBytes: &avail, ObservedAt: &observed, Source: "coder_agent"}
		if best == nil || at.After(bestAt) {
			best, bestAt = candidate, at
		}
	}
	if best == nil {
		return fallback
	}
	if persistedAt.After(bestAt) {
		return fallback
	}
	_ = s.Store.SaveHomeDiskObservation(ctx, store.HomeDiskObservation{
		OwnerID: owner, VolumeName: home.VolumeName, TotalBytes: *best.TotalBytes,
		UsedBytes: *best.UsedBytes, AvailableBytes: *best.AvailableBytes,
		ObservedAt: bestAt, Source: "coder_agent",
	}, now)
	return best
}

func (s *Server) persistedDiskUsage(ctx context.Context, owner uuid.UUID, volume string, now time.Time) (*PublicDiskUsage, time.Time) {
	obs, err := s.Store.LatestHomeDiskObservation(ctx, owner, volume)
	if err != nil {
		return nil, time.Time{}
	}
	status := "fresh"
	if now.Sub(obs.ObservedAt) > 120*time.Second {
		status = "stale"
	}
	observed := obs.ObservedAt.UTC().Format(time.RFC3339)
	total, used, avail := obs.TotalBytes, obs.UsedBytes, obs.AvailableBytes
	return &PublicDiskUsage{Status: status, TotalBytes: &total, UsedBytes: &used,
		AvailableBytes: &avail, ObservedAt: &observed, Source: "coder_agent"}, obs.ObservedAt
}

func findAgentMetadata(raw json.RawMessage, key string) (string, string, bool) {
	var v any
	if json.Unmarshal(raw, &v) != nil {
		return "", "", false
	}
	var walk func(any) (string, string, bool)
	walk = func(x any) (string, string, bool) {
		switch t := x.(type) {
		case map[string]any:
			match := false
			if k, _ := t["key"].(string); k == key {
				match = true
			}
			if desc, ok := t["description"].(map[string]any); ok {
				if k, _ := desc["key"].(string); k == key {
					match = true
				}
			}
			if match {
				if r, ok := t["result"].(map[string]any); ok {
					if errText, _ := r["error"].(string); errText != "" {
						return "", "", false
					}
					val, _ := r["value"].(string)
					collected, _ := r["collected_at"].(string)
					if val != "" && collected != "" {
						return val, collected, true
					}
				}
			}
			for _, child := range t {
				if a, b, ok := walk(child); ok {
					return a, b, ok
				}
			}
		case []any:
			for _, child := range t {
				if a, b, ok := walk(child); ok {
					return a, b, ok
				}
			}
		}
		return "", "", false
	}
	return walk(v)
}
