package httpapi_test

import (
	"context"
	"encoding/json"
	"fmt"
	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

type r31TimedReader struct {
	runtimeWorkspaces
	budgetSeen bool
}

func (m *r31TimedReader) WorkspaceBuildInfoOwn(ctx context.Context, _ uuid.UUID, _ uuid.UUID) (uuid.UUID, uuid.UUID, *bool, error) {
	deadline, ok := ctx.Deadline()
	m.budgetSeen = ok && time.Until(deadline) <= 5*time.Second
	return m.build, m.tv, nil, nil
}

func TestCoordinatorR31ProducerAndResponse(t *testing.T) {
	owner := uuid.MustParse("11111111-1111-4111-8111-111111111111")
	ws := uuid.MustParse("33333333-3333-4333-8333-333333333333")
	build, tv, agent := uuid.New(), uuid.New(), uuid.New()
	now := time.Date(2026, 11, 14, 12, 0, 0, 0, time.UTC)
	volume := "home-" + strings.ReplaceAll(owner.String(), "-", "")
	positive := runtimeMetadataJSON(build.String(), agent.String(), owner.String(), ws.String(), volume, now.Add(-time.Minute), `[]`)
	var outer map[string]any
	if err := json.Unmarshal(positive, &outer); err != nil {
		t.Fatal(err)
	}
	wrap := func(value string) []byte {
		return []byte(fmt.Sprintf(`{"build_id":%q,"agent_id":%q,"agents":[{"metadata":[{"key":"workspace_runtime_v1","result":{"value":%q,"collected_at":%q}}]}]}`, build, agent, value, now.Add(-time.Minute).Format(time.RFC3339)))
	}
	fixture, err := os.ReadFile(os.Getenv("R31_PRODUCER_FIXTURE"))
	if err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		name      string
		body      []byte
		wantFresh bool
	}{
		{"original-flat-positive", positive, true},
		{"first-upstream-budget", positive, true},
		{"actual-W1-producer", wrap(string(fixture)), true},
		{"missing-current-build-and-agent", func() []byte {
			delete(outer, "build_id")
			delete(outer, "agent_id")
			b, _ := json.Marshal(outer)
			return b
		}(), false},
		{"unavailable-source-with-numbers", func() []byte {
			return []byte(strings.Replace(string(positive), `\"limit_vcpu\":8`, `\"status\":\"unavailable\",\"limit_vcpu\":8`, 1))
		}(), false},
		{"zero-cpu-limit", []byte(strings.ReplaceAll(strings.ReplaceAll(strings.ReplaceAll(string(positive), `\"limit_vcpu\":8`, `\"limit_vcpu\":0`), `\"usage_vcpu\":0.5`, `\"usage_vcpu\":0`), `\"usage_percent_of_limit\":6.25`, `\"usage_percent_of_limit\":0`)), false},
		{"old-build-rejected", runtimeMetadataJSON(uuid.NewString(), agent.String(), owner.String(), ws.String(), volume, now, `[]`), false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			reader := &r31TimedReader{runtimeWorkspaces: runtimeWorkspaces{build: build, tv: tv, meta: map[uuid.UUID][]byte{ws: tc.body}}}
			e, _ := r5Env(t, staticResources{raw: []byte(snapshotJSON)}, reader)
			ctx := context.Background()
			if _, err := e.st.EnsureSubject(ctx, owner, "r31-synthetic", ""); err != nil {
				t.Fatal(err)
			}
			_, err := e.st.Pool().Exec(ctx, `INSERT INTO workspace_bindings
    (workspace_id,coder_user_id,template_id,template_version_id,namespace,pool_id,cpu_millicores,memory_bytes,gpu_standard,gpu_premium,scratch_bytes,reservation_id,build_id,registered_at,spec_revision)
    VALUES ($1,$2,$3,$4,$5,'cpu',8000,17179869184,0,0,0,$6,$7,$8,1)`, ws, owner, uuid.New(), tv, "coder-u-r31", uuid.New(), build, now)
			if err != nil {
				t.Fatal(err)
			}
			token := e.login(t, coder.User{ID: owner, Username: "r31-synthetic", Status: "active"})
			status, body := e.userDo(t, "GET", "/api/v2/lab/platform/workspaces/"+ws.String()+"/usage", token, nil)
			if status != 200 {
				t.Fatalf("HTTP %d", status)
			}
			var result struct {
				Status string `json:"status"`
				CPU    struct {
					Status string   `json:"status"`
					Limit  *float64 `json:"limit_vcpu"`
				} `json:"cpu"`
				Memory struct {
					Status string `json:"status"`
				} `json:"memory"`
			}
			if err := json.Unmarshal(body, &result); err != nil {
				t.Fatal(err)
			}
			if tc.wantFresh {
				if result.CPU.Status != "fresh" || result.CPU.Limit == nil || *result.CPU.Limit != 8 || result.Memory.Status != "fresh" {
					t.Errorf("valid producer was not usable: %s", body)
				}
			} else if result.CPU.Status == "fresh" {
				t.Errorf("invalid identity/source/limit accepted as fresh: %s", body)
			}
			if tc.name == "original-flat-positive" {
				if err := os.WriteFile(filepath.Join(os.Getenv("R31_OUTPUT"), "actual-policy-response.json"), body, 0600); err != nil {
					t.Fatal(err)
				}
			}
			if tc.name == "first-upstream-budget" && !reader.budgetSeen {
				t.Error("first upstream build read has no five-second collection deadline")
			}
			if tc.name == "actual-W1-producer" {
				t.Run("age-applies-to-every-valid-source", func(t *testing.T) {
					reader.meta[ws] = []byte(strings.Replace(string(tc.body), now.Add(-time.Minute).Format(time.RFC3339), now.Add(-5*time.Minute).Format(time.RFC3339), 1))
					_, staleBody := e.userDo(t, "GET", "/api/v2/lab/platform/workspaces/"+ws.String()+"/usage", token, nil)
					var stale struct {
						Status string `json:"status"`
						CPU    struct {
							Status string `json:"status"`
						} `json:"cpu"`
						Memory struct {
							Status string `json:"status"`
						} `json:"memory"`
						Disk struct {
							Status string `json:"status"`
						} `json:"disk"`
					}
					if err := json.Unmarshal(staleBody, &stale); err != nil {
						t.Fatal(err)
					}
					if stale.Status != "stale" || stale.CPU.Status != "stale" || stale.Memory.Status != "stale" || stale.Disk.Status != "stale" {
						t.Errorf("old metadata retains fresh child sources: %s", staleBody)
					}
				})
				t.Run("gpu-mismatch-is-unavailable", func(t *testing.T) {
					for _, rawStatus := range []string{"mismatch", "unknown", "fresh-empty", "fresh-invalid-row"} {
						t.Run(rawStatus, func(t *testing.T) {
							var producer map[string]any
							if err := json.Unmarshal(fixture, &producer); err != nil {
								t.Fatal(err)
							}
							producer["gpus_status"] = rawStatus
							if strings.HasPrefix(rawStatus, "fresh-") {
								producer["gpus_status"] = "fresh"
							}
							if rawStatus == "fresh-invalid-row" {
								producer["gpus"] = []any{map[string]any{"uuid": "GPU-synthetic", "model": "T4", "status": "fresh", "memory_total_bytes": 16, "memory_used_bytes": 32, "utilization_percent": 0}}
							}
							value, _ := json.Marshal(producer)
							reader.meta[ws] = wrap(string(value))
							_, mismatchBody := e.userDo(t, "GET", "/api/v2/lab/platform/workspaces/"+ws.String()+"/usage", token, nil)
							var gpu struct {
								Status string `json:"gpus_status"`
							}
							if err := json.Unmarshal(mismatchBody, &gpu); err != nil {
								t.Fatal(err)
							}
							if gpu.Status != "unavailable" {
								t.Errorf("GPU invalid source is not the contracted unavailable state: %s", mismatchBody)
							}
						})
					}
				})
			}
		})
	}
}
