package httpapi

import (
	"context"
	"encoding/json"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
)

func TestCoordinatorR23OfficialDescriptionResult(t *testing.T) {
	raw := json.RawMessage(`[{"description":{"key":"personal_disk_usage_v1"},"result":{"value":"{}","collected_at":"2026-11-26T11:20:08Z","error":""}}]`)
	value, at, ok := findAgentMetadata(raw, "personal_disk_usage_v1")
	if !ok || value != "{}" || at != "2026-11-26T11:20:08Z" {
		t.Fatalf("official description.key + sibling result was not read: %q %q %v", value, at, ok)
	}
}

type coordinatorR23MetadataReader struct {
	workspaceID uuid.UUID
	metadata    json.RawMessage
}

func (m coordinatorR23MetadataReader) ListOwn(context.Context, uuid.UUID, int, string) (json.RawMessage, error) {
	return json.Marshal(map[string]any{"items": []any{map[string]any{"id": m.workspaceID}}})
}
func (m coordinatorR23MetadataReader) ConnectionsOwn(context.Context, uuid.UUID, uuid.UUID) (json.RawMessage, error) {
	return nil, nil
}
func (m coordinatorR23MetadataReader) AgentMetadataOwn(context.Context, uuid.UUID, uuid.UUID) (json.RawMessage, error) {
	return m.metadata, nil
}

// Exercise the actual Home selection function without a database or cluster.
func TestCoordinatorR23DiskNumbersMustBePresentAndConsistent(t *testing.T) {
	owner, workspace := uuid.New(), uuid.New()
	now := time.Date(2026, 11, 26, 12, 0, 0, 0, time.UTC)
	for _, name := range []string{"valid", "missing-used", "null-used", "missing-available", "impossible-sum", "unsafe-integer"} {
		t.Run(name, func(t *testing.T) {
			payload := map[string]any{"schema_version": 1, "owner_id": owner.String(), "workspace_id": workspace.String(),
				"volume_name": "pvc-test", "total_bytes": int64(1000), "used_bytes": int64(100), "available_bytes": int64(900)}
			switch name {
			case "missing-used":
				delete(payload, "used_bytes")
			case "null-used":
				payload["used_bytes"] = nil
			case "missing-available":
				delete(payload, "available_bytes")
			case "impossible-sum":
				payload["used_bytes"] = 800
			case "unsafe-integer":
				payload["total_bytes"] = int64(9007199254740992)
			}
			value, _ := json.Marshal(payload)
			raw, _ := json.Marshal([]any{map[string]any{"description": map[string]any{"key": "personal_disk_usage_v1"},
				"result": map[string]any{"value": string(value), "collected_at": now.Format(time.RFC3339), "error": ""}}})
			s := &Server{Workspaces: coordinatorR23MetadataReader{workspaceID: workspace, metadata: raw}, Now: func() time.Time { return now }}
			usage := s.homeDiskUsage(context.Background(), owner, &model.Home{VolumeName: "pvc-test"})
			if name == "valid" {
				if usage == nil || usage.Status != "fresh" || usage.UsedBytes == nil || *usage.UsedBytes != 100 {
					t.Fatalf("valid metadata lost: %+v", usage)
				}
			} else if usage == nil || usage.Status != "unavailable" || usage.UsedBytes != nil {
				t.Fatalf("invalid %s must be unavailable/null, got %+v", name, usage)
			}
		})
	}
}

func TestCoordinatorR23ErrorResultIsUnavailable(t *testing.T) {
	raw := json.RawMessage(`[{"key":"personal_disk_usage_v1","description":{"key":"personal_disk_usage_v1"},"result":{"value":"{}","collected_at":"2026-11-26T11:20:08Z","error":"script timed out"}}]`)
	if _, _, ok := findAgentMetadata(raw, "personal_disk_usage_v1"); ok {
		t.Fatal("metadata with nonempty result.error must not be displayed as fresh")
	}
}
