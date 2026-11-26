package httpapi

import (
	"encoding/json"
	"testing"
)

func TestCoordinatorR23OfficialDescriptionResult(t *testing.T) {
	raw := json.RawMessage(`[{"description":{"key":"personal_disk_usage_v1"},"result":{"value":"{}","collected_at":"2026-11-26T11:20:08Z","error":""}}]`)
	value, at, ok := findAgentMetadata(raw, "personal_disk_usage_v1")
	if !ok || value != "{}" || at != "2026-11-26T11:20:08Z" {
		t.Fatalf("official description.key + sibling result was not read: %q %q %v", value, at, ok)
	}
}

func TestCoordinatorR23ErrorResultIsUnavailable(t *testing.T) {
	raw := json.RawMessage(`[{"key":"personal_disk_usage_v1","description":{"key":"personal_disk_usage_v1"},"result":{"value":"{}","collected_at":"2026-11-26T11:20:08Z","error":"script timed out"}}]`)
	if _, _, ok := findAgentMetadata(raw, "personal_disk_usage_v1"); ok {
		t.Fatal("metadata with nonempty result.error must not be displayed as fresh")
	}
}
