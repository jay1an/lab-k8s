package admission

import (
	"context"
	"encoding/json"
	"testing"

	"lab.example.org/lab-runtime/internal/decision"
	"lab.example.org/lab-runtime/internal/project"
)

const gcSA = "system:serviceaccount:kube-system:generic-garbage-collector"

func gcObject(kind string) map[string]any {
	return map[string]any{
		"apiVersion": "apps/v1", "kind": kind,
		"metadata": map[string]any{
			"name":      "coder-3aaf7f16-e95f-4e45-a454-40a120aa249f",
			"namespace": testNamespace, "uid": "gc-object-uid", "generation": float64(3),
			"deletionTimestamp": "2026-12-03T00:00:00Z",
			"labels":            map[string]any{"app": "coder-workspace", project.WorkspaceIDLabel: testWorkspace},
			"annotations":       map[string]any{"lab.example/keep": "yes"},
			"ownerReferences": []any{map[string]any{"apiVersion": "apps/v1", "kind": "Deployment",
				"name": "owner", "uid": "owner-uid", "controller": true}},
			"finalizers": []any{"foregroundDeletion", "lab.example/keep"},
		},
		"spec":   map[string]any{"replicas": float64(1), "selector": map[string]any{"matchLabels": map[string]any{"app": "x"}}},
		"status": map[string]any{"replicas": float64(0)},
	}
}

func gcRequest(kind, operation, username string, oldObj, newObj map[string]any) *admissionRequest {
	req := &admissionRequest{UID: "gc-review", Kind: groupVersionKind{Group: "apps", Version: "v1", Kind: kind},
		Namespace: testNamespace, Operation: operation, UserInfo: userInfo{Username: username}}
	if oldObj != nil {
		req.OldObject, _ = json.Marshal(oldObj)
	}
	if newObj != nil {
		req.Object, _ = json.Marshal(newObj)
	}
	return req
}

func gcNew(old map[string]any) map[string]any {
	raw, _ := json.Marshal(old)
	var out map[string]any
	_ = json.Unmarshal(raw, &out)
	out["metadata"].(map[string]any)["finalizers"] = []any{"lab.example/keep"}
	out["metadata"].(map[string]any)["resourceVersion"] = "999"
	out["metadata"].(map[string]any)["managedFields"] = []any{map[string]any{"manager": "gc"}}
	return out
}

func TestGCUpdateOnlyRemovesForegroundFinalizer(t *testing.T) {
	for _, kind := range []string{"ReplicaSet", "Deployment"} {
		t.Run(kind, func(t *testing.T) {
			provider := &fakeProvider{verdict: decision.Decision{Allow: true}}
			handler, server := newHandler(t, provider)
			defer server.Close()
			old := gcObject(kind)
			resp := handler.Review(context.Background(), gcRequest(kind, "UPDATE", gcSA, old, gcNew(old)))
			if !resp.Allowed || provider.called != 0 {
				t.Fatalf("GC foreground deletion rejected or queried Policy: %+v calls=%d", resp.Status, provider.called)
			}
		})
	}
}

func TestGCUpdateRejectsEverythingElse(t *testing.T) {
	base := gcObject("ReplicaSet")
	cases := []struct {
		name, operation, username string
		old, new                  map[string]any
	}{
		{"wrong-identity", "UPDATE", "system:serviceaccount:kube-system:replicaset-controller", base, gcNew(base)},
		{"create", "CREATE", gcSA, nil, gcNew(base)},
		{"not-deleting", "UPDATE", gcSA, func() map[string]any {
			o := gcObject("ReplicaSet")
			delete(o["metadata"].(map[string]any), "deletionTimestamp")
			return o
		}(), func() map[string]any {
			o := gcNew(gcObject("ReplicaSet"))
			delete(o["metadata"].(map[string]any), "deletionTimestamp")
			return o
		}()},
		{"spec-change", "UPDATE", gcSA, base, func() map[string]any { n := gcNew(base); n["spec"].(map[string]any)["replicas"] = float64(2); return n }()},
		{"label-change", "UPDATE", gcSA, base, func() map[string]any {
			n := gcNew(base)
			n["metadata"].(map[string]any)["labels"].(map[string]any)["app"] = "other"
			return n
		}()},
		{"extra-finalizer", "UPDATE", gcSA, base, func() map[string]any {
			n := gcNew(base)
			n["metadata"].(map[string]any)["finalizers"] = []any{"lab.example/keep", "other"}
			return n
		}()},
		{"missing-old", "UPDATE", gcSA, nil, gcNew(base)},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			handler, server := newHandler(t, &fakeProvider{verdict: decision.Decision{Allow: true}})
			defer server.Close()
			if got := handler.Review(context.Background(), gcRequest("ReplicaSet", tc.operation, tc.username, tc.old, tc.new)); got.Allowed {
				t.Fatalf("GC bypass accepted %s", tc.name)
			}
		})
	}
}
