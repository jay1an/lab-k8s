package policy

import (
	"encoding/json"
	"testing"
)

func TestWorkspaceProjectionResourceFormats(t *testing.T) {
	want := WorkspaceProjection{ID: "ws", CPUMillicores: 1500, MemoryBytes: 2147483648, GPUStandard: 0, GPUPremium: 1}
	for name, raw := range map[string]string{
		"v1.1":          `{"id":"ws","cpu_millicores":1500,"memory_bytes":2147483648,"gpu_standard":0,"gpu_premium":1}`,
		"policy":        `{"id":"ws","spec":{"id":"not-an-identity","cpu_millicores":1500,"memory_bytes":2147483648,"gpu_standard":0,"gpu_premium":1}}`,
		"explicit zero": `{"id":"ws","spec":{"cpu_millicores":1500,"memory_bytes":2147483648,"gpu_standard":1,"gpu_premium":1},"gpu_standard":0}`,
	} {
		t.Run(name, func(t *testing.T) {
			var got WorkspaceProjection
			if err := json.Unmarshal([]byte(raw), &got); err != nil || got != want {
				t.Fatalf("decoded %+v, want %+v, err %v", got, want, err)
			}
		})
	}
}

func TestWorkspaceProjectionReuseAndMalformedResources(t *testing.T) {
	got := WorkspaceProjection{ID: "old", CPUMillicores: 1000, GPUStandard: 2}
	if err := json.Unmarshal([]byte(`{"id":"fresh"}`), &got); err != nil || got != (WorkspaceProjection{ID: "fresh"}) {
		t.Fatalf("prior workspace leaked into new projection: %+v, %v", got, err)
	}
	for _, raw := range []string{`{"spec":{"cpu_millicores":"bad"}}`, `{"gpu_premium":0.5}`} {
		if json.Unmarshal([]byte(raw), &got) == nil {
			t.Errorf("accepted malformed projection: %s", raw)
		}
	}
}
