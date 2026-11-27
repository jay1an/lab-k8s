package admission

import (
	"context"
	"testing"

	"lab.example.org/lab-runtime/internal/controller"
	"lab.example.org/lab-runtime/internal/policy"
)

func TestRealInitProducerPassesAdmissionAndLimits(t *testing.T) {
	handler, server := newHandler(t, &fakeProvider{})
	defer server.Close()
	const image = "lab.local/cpu-dev@sha256:2bfaec204cfe83e0b8bf8bdb451a0ebbb8660c93221189bc4535d3959421db76"
	handler.HomeInitImage = image
	task := &policy.HomeTask{TaskID: "task-1", CoderUserID: testOwner, Namespace: testNamespace,
		Attempt: 2, LeaseID: "lease-2"}
	name, pod := controller.HomeInitPodObject(image, task, "home-alice", "pvc-current", testNamespace, 10001, 10001)
	labels := pod["metadata"].(map[string]any)["labels"].(map[string]any)
	if labels["lab.example/home-uid"] != "10001" || labels["lab.example/home-gid"] != "10001" {
		t.Fatalf("producer omitted decimal identity labels: %+v", labels)
	}
	if labels["lab.example/pvc-uid"] != "pvc-current" || labels["lab.example/home-task-id"] != "task-1" {
		t.Fatalf("producer did not bind PVC/task: %+v", labels)
	}
	spec := pod["spec"].(map[string]any)
	ctr := spec["containers"].([]any)[0].(map[string]any)
	if ctr["workingDir"] != "/" {
		t.Fatalf("init container must use an explicit safe workingDir, got %+v", ctr["workingDir"])
	}
	res := ctr["resources"].(map[string]any)
	req, lim := res["requests"].(map[string]any), res["limits"].(map[string]any)
	if req["cpu"] != "100m" || req["memory"] != "128Mi" || lim["cpu"] != "100m" || lim["memory"] != "128Mi" {
		t.Fatalf("resources do not meet the live 100m/128Mi LimitRange: %+v", res)
	}
	resp := handler.Review(context.Background(), requestFor("Pod", pod, runtimeSA))
	if !resp.Allowed {
		t.Fatalf("real init producer was denied: %+v name=%s", resp.Status, name)
	}
	if resp.AuditAnnotations["lab.example/pvc-uid"] != "pvc-current" {
		t.Fatalf("audit did not bind pvc uid: %+v", resp.AuditAnnotations)
	}
	// A copied object with a mismatched/removed identity label is still denied.
	bad := *(&pod)
	badLabels := map[string]any{}
	for k, v := range labels {
		badLabels[k] = v
	}
	badLabels["lab.example/home-uid"] = "10002"
	bad["metadata"] = map[string]any{"name": name + "-bad", "namespace": testNamespace, "labels": badLabels}
	if r := handler.Review(context.Background(), requestFor("Pod", bad, runtimeSA)); r.Allowed {
		t.Fatal("mismatched uid label was allowed")
	}
}
