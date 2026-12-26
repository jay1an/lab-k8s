package httpapi_test

import (
	"context"
	"encoding/json"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
)

func TestR36GPUAssignmentVisibilityAndPrivacy(t *testing.T) {
	owner, other, admin := uuid.New(), uuid.New(), uuid.New()
	wsID, buildID, resID := uuid.New(), uuid.New(), uuid.New()
	raw := mutateSnapshot(t, func(doc map[string]any) {
		n := doc["nodes"].([]any)[0].(map[string]any)
		n["gpu_assignment"] = map[string]any{"observed_at": "2026-11-14T11:59:50Z", "status": "fresh", "items": []any{
			map[string]any{"gpu_uuid": "GPU-1", "allocation": "allocated", "pod": map[string]any{
				"namespace": model.NamespaceFor(owner), "name": "owner-gpu-pod", "uid": "pod-owner-1", "container": "workspace"}},
			map[string]any{"gpu_uuid": "GPU-2", "allocation": "unallocated"},
		}}
		n["gpu_pods"] = []any{map[string]any{"node": n["name"], "pod_uid": "pod-owner-1",
			"namespace": model.NamespaceFor(owner), "workspace_id": wsID.String(), "build_id": buildID.String(),
			"reservation_id": resID.String(), "spec_revision": "1", "gpu_cards": 1}}
	})
	e, _ := r5Env(t, staticResources{raw: raw}, staticWorkspaces{})
	ctx := context.Background()
	for _, u := range []struct {
		id   uuid.UUID
		name string
	}{{owner, "r36-owner"}, {other, "r36-other"}, {admin, "r36-admin"}} {
		if _, err := e.st.EnsureSubject(ctx, u.id, u.name, ""); err != nil {
			t.Fatal(err)
		}
	}
	if err := e.st.BootstrapAdmin(ctx, admin, "r36-admin"); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(ctx, `UPDATE gpu_types SET whole_card=true,mixed_card_node=false,
       node_selectors_verified=true,node_selector='{"lab.example/gpu-model":"Tesla-T4"}'::jsonb
       WHERE type_id='tesla-t4-16gb'`); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(ctx, `INSERT INTO reservations
		(id,subject_id,workspace_id,pool_id,cpu_millicores,memory_bytes,gpu_standard,gpu_premium,scratch_bytes,gpu_type_id,
		 state,build_intent_id,build_id,spec_revision,created_at,expires_at)
		VALUES ($1,$2,$3,'gpu-standard',1000,1073741824,1,0,0,'tesla-t4-16gb','COMMITTED',$4,$5,1,now(),now()+interval '1 hour')`,
		resID, owner, wsID, uuid.New(), buildID); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.RegisterBindingRevision(ctx, model.WorkspaceBinding{WorkspaceID: wsID, WorkspaceName: "owner-gpu",
		CoderUserID: owner, TemplateID: uuid.New(), TemplateVersionID: uuid.New(),
		Namespace: model.NamespaceFor(owner), Pool: model.PoolGPUStandard,
		Spec:          model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30, GPUStandard: 1, GPUTypeID: "tesla-t4-16gb"},
		ReservationID: resID, BuildID: &buildID, RegisteredAt: time.Now().UTC()}); err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		name     string
		id       uuid.UUID
		wantName bool
	}{{"owner", owner, true}, {"other", other, false}, {"admin", admin, true}} {
		session := e.login(t, coder.User{ID: tc.id, Username: tc.name, Status: "active"})
		code, body := e.userDo(t, "GET", "/api/v2/lab/platform/resources/snapshot", session, nil)
		if code != 200 {
			t.Fatalf("%s: %d %s", tc.name, code, body)
		}
		if strings.Contains(string(body), "gpu_assignment") || strings.Contains(string(body), "gpu_pods") ||
			strings.Contains(string(body), "pod-owner-1") || strings.Contains(string(body), `"workspace_name":"owner-gpu"`) != tc.wantName {
			t.Fatalf("%s privacy/name: %s", tc.name, body)
		}
		var doc struct {
			Nodes []struct {
				GPUDevices []struct {
					UUID, Allocation string
					WorkspaceName    *string `json:"workspace_name"`
					PermissionLabel  *string `json:"permission_label"`
				} `json:"gpu_devices"`
			} `json:"nodes"`
		}
		if err := json.Unmarshal(body, &doc); err != nil {
			t.Fatal(err)
		}
		dev := doc.Nodes[0].GPUDevices
		if len(dev) != 2 || dev[0].Allocation != "allocated" || dev[1].Allocation != "unallocated" {
			t.Fatalf("%s allocations: %s", tc.name, body)
		}
		if want := "标准"; dev[0].PermissionLabel == nil || *dev[0].PermissionLabel != want {
			t.Fatalf("%s tier: %s", tc.name, body)
		}
		if tc.wantName && (dev[0].WorkspaceName == nil || *dev[0].WorkspaceName != "owner-gpu") {
			t.Fatalf("%s missing name: %s", tc.name, body)
		}
		if !tc.wantName && dev[0].WorkspaceName != nil {
			t.Fatalf("%s leaked name: %s", tc.name, body)
		}
	}
}

func TestR36DropsUnverifiedUpstreamWorkspaceName(t *testing.T) {
	raw := mutateSnapshot(t, func(doc map[string]any) {
		node := doc["nodes"].([]any)[0].(map[string]any)
		device := node["gpu_devices"].([]any)[0].(map[string]any)
		device["workspace_name"] = "unverified-upstream-workspace"
	})
	e, _ := r5Env(t, staticResources{raw: raw}, staticWorkspaces{})
	session := e.login(t, coder.User{ID: uuid.New(), Username: "r36-unrelated", Status: "active"})
	code, body := e.userDo(t, "GET", "/api/v2/lab/platform/resources/snapshot", session, nil)
	if code != 200 {
		t.Fatalf("resource page: %d %s", code, body)
	}
	if strings.Contains(string(body), "unverified-upstream-workspace") {
		t.Fatalf("unverified upstream workspace name leaked: %s", body)
	}
}
