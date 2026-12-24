package admission

import (
	"context"
	"strings"
	"testing"

	"lab.example.org/lab-runtime/internal/project"
)

func TestIdleDAVHistoryGC(t *testing.T) {
	handler, server := newHandler(t, &fakeProvider{})
	defer server.Close()
	sid := strings.Repeat("c", 32)
	name := "exchange-dav-" + sid + "-59d34f67c9"
	for _, kind := range []string{"allowed", "other-user", "missing-owner", "another-label", "active", "pod-still-running", "wrong-kind", "not-deleting", "extra-finalizer", "rewrite", "different-controller", "unobserved", "another-name", "not-dav"} {
		t.Run(kind, func(t *testing.T) {
			old := gcObject("ReplicaSet")
			meta := mapOf(old, "metadata")
			labels := map[string]any{project.DAVAppLabel: project.DAVAppValue, project.StorageIDLabel: sid, "pod-template-hash": "59d34f67c9"}
			meta["name"], meta["labels"], meta["finalizers"] = name, labels, []any{"orphan"}
			ref := meta["ownerReferences"].([]any)[0].(map[string]any)
			ref["name"] = "exchange-dav-" + sid
			spec := mapOf(old, "spec")
			spec["replicas"] = float64(0)
			spec["template"] = map[string]any{"metadata": map[string]any{"labels": labels}}
			mapOf(old, "status")["observedGeneration"] = meta["generation"]
			who := gcSA
			switch kind {
			case "other-user":
				who = "system:serviceaccount:kube-system:replicaset-controller"
			case "missing-owner":
				delete(meta, "ownerReferences")
			case "another-label":
				labels[project.StorageIDLabel] = "wrong"
			case "active":
				spec["replicas"] = float64(1)
			case "pod-still-running":
				mapOf(old, "status")["replicas"] = float64(1)
			case "wrong-kind":
				old["kind"] = "Deployment"
			case "not-deleting":
				delete(meta, "deletionTimestamp")
			case "extra-finalizer":
				meta["finalizers"] = []any{"orphan", "other"}
			case "different-controller":
				ref["name"] = "other"
			case "unobserved":
				delete(mapOf(old, "status"), "observedGeneration")
			case "not-dav":
				labels[project.DAVAppLabel] = "coder-workspace"
			}
			next := gcNew(old)
			delete(mapOf(next, "metadata"), "finalizers")
			if kind == "rewrite" {
				mapOf(next, "spec")["replicas"] = float64(1)
			}
			req := gcRequest("ReplicaSet", "UPDATE", who, old, next)
			req.Name = name
			if kind == "another-name" {
				req.Name += "bad"
			}
			req.Resource.Group, req.Resource.Version, req.Resource.Resource = "apps", "v1", "replicasets"
			result := handler.Review(context.Background(), req)
			if result.Allowed != (kind == "allowed") {
				t.Fatalf("GC %s: allowed=%t detail=%+v", kind, result.Allowed, result.Status)
			}
		})
	}
}
