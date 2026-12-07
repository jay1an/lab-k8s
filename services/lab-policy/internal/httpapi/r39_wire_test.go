package httpapi_test

import (
	"encoding/json"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

func TestR39GPUTypesMaxSingleNode(t *testing.T) {
	raw := mutateSnapshot(t, func(doc map[string]any) {
		nodes := doc["nodes"].([]any)
		second := map[string]any{}
		for k, v := range nodes[0].(map[string]any) {
			second[k] = v
		}
		second["name"] = "lab-t4-02"
		second["gpu_devices"] = []any{
			map[string]any{"index": 0, "uuid": "GPU-3", "model": "Tesla T4", "memory_total_bytes": int64(17179869184), "allocation": "unallocated"},
			map[string]any{"index": 1, "uuid": "GPU-4", "model": "Tesla T4", "memory_total_bytes": int64(17179869184), "allocation": "unallocated"},
		}
		second["physical_gpu_count"] = 2
		second["allocated"] = map[string]any{"gpu_cards": 1, "cpu_millis": 0, "memory_bytes": 0}
		doc["nodes"] = append(nodes, second)
	})
	e, _ := r5Env(t, staticResources{raw: raw}, staticWorkspaces{})
	if _, err := e.st.Pool().Exec(t.Context(), `UPDATE gpu_types SET capacity_known=true,total=4,available=3,node_selectors_verified=true WHERE type_id='tesla-t4-16gb'`); err != nil {
		t.Fatal(err)
	}
	session := e.login(t, coder.User{ID: uuid.New(), Username: "r39-wire", Status: "active"})
	code, body := e.userDo(t, "GET", "/api/v2/lab/platform/gpu-types", session, nil)
	if code != 200 {
		t.Fatalf("gpu types: %d %s", code, body)
	}
	var out struct {
		Items []struct {
			TypeID        string `json:"type_id"`
			Available     *int   `json:"available"`
			MaxSingleNode *int   `json:"max_single_node"`
		} `json:"items"`
	}
	if err := json.Unmarshal(body, &out); err != nil {
		t.Fatal(err)
	}
	for _, it := range out.Items {
		if it.TypeID != "tesla-t4-16gb" {
			continue
		}
		if it.Available == nil || *it.Available != 3 || it.MaxSingleNode == nil || *it.MaxSingleNode != 1 {
			t.Fatalf("max_single_node: %s", body)
		}
		return
	}
	t.Fatal("tesla type missing")
}

func TestR39GPUTypesUnknownWhenAllocationMissingOrStale(t *testing.T) {
	for _, tc := range []struct {
		name   string
		mutate func(map[string]any)
	}{
		{"missing-cards", func(doc map[string]any) {
			n := doc["nodes"].([]any)[0].(map[string]any)
			n["allocated"] = map[string]any{"cpu_millis": 0, "memory_bytes": 0}
		}},
		{"null-cards", func(doc map[string]any) {
			n := doc["nodes"].([]any)[0].(map[string]any)
			n["allocated"].(map[string]any)["gpu_cards"] = nil
		}},
		{"stale", func(doc map[string]any) {
			doc["sources"].(map[string]any)["inventory"].(map[string]any)["status"] = "stale"
		}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			raw := mutateSnapshot(t, tc.mutate)
			e, _ := r5Env(t, staticResources{raw: raw}, staticWorkspaces{})
			if _, err := e.st.Pool().Exec(t.Context(), `UPDATE gpu_types SET capacity_known=true,total=2,available=2,node_selectors_verified=true WHERE type_id='tesla-t4-16gb'`); err != nil {
				t.Fatal(err)
			}
			session := e.login(t, coder.User{ID: uuid.New(), Username: "r39-unknown", Status: "active"})
			code, body := e.userDo(t, "GET", "/api/v2/lab/platform/gpu-types", session, nil)
			if code != 200 {
				t.Fatalf("gpu types: %d %s", code, body)
			}
			var out struct {
				Items []struct {
					TypeID        string `json:"type_id"`
					MaxSingleNode *int   `json:"max_single_node"`
				} `json:"items"`
			}
			if err := json.Unmarshal(body, &out); err != nil {
				t.Fatal(err)
			}
			for _, it := range out.Items {
				if it.TypeID == "tesla-t4-16gb" {
					if it.MaxSingleNode != nil {
						t.Fatalf("expected null max_single_node: %s", body)
					}
					return
				}
			}
			t.Fatal("type missing")
		})
	}
}
