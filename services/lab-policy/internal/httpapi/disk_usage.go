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
	ctx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	if home == nil || home.VolumeName == "" || s.Workspaces == nil {
		return unavailable
	}
	meta, ok := s.Workspaces.(AgentMetadataReader)
	if !ok {
		meta = nil
	}
	now := s.now().UTC()
	var best *PublicDiskUsage
	var bestAt time.Time
	if meta != nil {
		raw, err := s.Workspaces.ListOwn(ctx, owner, 100, "")
		if err != nil {
			return unavailable
		}
		var list struct {
			Items []struct {
				ID uuid.UUID `json:"id"`
			} `json:"items"`
		}
		if json.Unmarshal(raw, &list) != nil {
			return unavailable
		}
		candidates := 0
		for _, item := range list.Items {
			if item.ID == uuid.Nil || candidates >= 20 || ctx.Err() != nil {
				continue
			}
			candidates++
			body, err := meta.AgentMetadataOwn(ctx, owner, item.ID)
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
	}
	if best != nil {
		_ = s.Store.SaveHomeDiskObservation(ctx, store.HomeDiskObservation{
			OwnerID: owner, VolumeName: home.VolumeName, TotalBytes: *best.TotalBytes,
			UsedBytes: *best.UsedBytes, AvailableBytes: *best.AvailableBytes,
			ObservedAt: bestAt, Source: "coder_agent",
		}, now)
	}
	persisted, err := s.Store.LatestHomeDiskObservation(ctx, owner, home.VolumeName)
	if err == nil && (best == nil || persisted.ObservedAt.After(bestAt)) {
		status := "fresh"
		if now.Sub(persisted.ObservedAt) > 120*time.Second {
			status = "stale"
		}
		observed := persisted.ObservedAt.UTC().Format(time.RFC3339)
		total, used, avail := persisted.TotalBytes, persisted.UsedBytes, persisted.AvailableBytes
		return &PublicDiskUsage{Status: status, TotalBytes: &total, UsedBytes: &used,
			AvailableBytes: &avail, ObservedAt: &observed, Source: "coder_agent"}
	}
	if best == nil {
		return unavailable
	}
	return best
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
