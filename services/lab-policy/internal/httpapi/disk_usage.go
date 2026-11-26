package httpapi

import (
	"context"
	"encoding/json"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
)

type diskUsageMetadata struct {
	SchemaVersion  int    `json:"schema_version"`
	OwnerID        string `json:"owner_id"`
	WorkspaceID    string `json:"workspace_id"`
	VolumeName     string `json:"volume_name"`
	TotalBytes     int64  `json:"total_bytes"`
	UsedBytes      int64  `json:"used_bytes"`
	AvailableBytes int64  `json:"available_bytes"`
}

func (s *Server) homeDiskUsage(ctx context.Context, owner uuid.UUID, home *model.Home) *PublicDiskUsage {
	unavailable := &PublicDiskUsage{Status: "unavailable", Source: "coder_agent"}
	if home == nil || home.VolumeName == "" || s.Workspaces == nil {
		return unavailable
	}
	meta, ok := s.Workspaces.(AgentMetadataReader)
	if !ok {
		return unavailable
	}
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
	now := s.now().UTC()
	var best *PublicDiskUsage
	var bestAt time.Time
	for _, item := range list.Items {
		if item.ID == uuid.Nil {
			continue
		}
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
		if d.TotalBytes <= 0 || d.UsedBytes < 0 || d.AvailableBytes < 0 || d.UsedBytes > d.TotalBytes || d.AvailableBytes > d.TotalBytes {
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
		total, used, avail := d.TotalBytes, d.UsedBytes, d.AvailableBytes
		candidate := &PublicDiskUsage{Status: status, TotalBytes: &total, UsedBytes: &used,
			AvailableBytes: &avail, ObservedAt: &observed, Source: "coder_agent"}
		if best == nil || at.After(bestAt) {
			best, bestAt = candidate, at
		}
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
