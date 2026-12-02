package controller

import (
	"context"
	"os"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

func TestW5R34JMigrationTaskInitAndReady(t *testing.T) {
	base := os.Getenv("W5_POLICY_URL")
	runtimeToken := os.Getenv("W5_RUNTIME_TOKEN")
	storageToken := os.Getenv("W5_STORAGE_TOKEN")
	owner := os.Getenv("W5_OWNER")
	taskID := os.Getenv("W5_TASK_ID")
	if base == "" || runtimeToken == "" || storageToken == "" || owner == "" || taskID == "" {
		t.Skip("env missing")
	}
	claim := "home-" + plainUUID(owner)
	ns := "coder-u-" + owner
	pvName := "lab-home-"+plainUUID(owner)+"-r34"
	pvcUID := "pvc-r34"
	pvc := map[string]any{
		"metadata": map[string]any{"uid": pvcUID, "labels": map[string]any{project.OwnerIDLabel: owner}},
		"spec": map[string]any{"storageClassName": "lab-home-longhorn", "volumeName": pvName,
			"accessModes": []any{"ReadWriteMany"}},
		"status": map[string]any{"phase": "Bound", "capacity": map[string]any{"storage": "100Gi"}},
	}
	pv := map[string]any{"spec": map[string]any{
		"capacity": map[string]any{"storage": "100Gi"},
		"claimRef": map[string]any{"uid": pvcUID, "name": claim, "namespace": ns},
		"csi":      map[string]any{"driver": "driver.longhorn.io", "volumeHandle": pvName},
	}}
	task := &policy.HomeTask{TaskID: taskID, CoderUserID: owner, Namespace: ns, Attempt: 1}
	initName, initPod := HomeInitPodObject("lab.local/init@sha256:000", task, claim, pvcUID, ns, 10000, 10000)
	initPod["status"] = map[string]any{"phase": "Succeeded"}
	objects := map[string]map[string]any{
		"pv/" + pvName: pv,
		"/api/v1/namespaces/" + ns + "/persistentvolumeclaims/" + claim: pvc,
		"/api/v1/namespaces/" + ns + "/pods/" + initName: initPod,
	}
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: objects}
	server := api.server(t); defer server.Close()
	client, err := kube.New(server.URL, "", nil); if err != nil { t.Fatal(err) }
	ctrl := &Controller{Client: client, Policy: policy.New(base, runtimeToken),
		StoragePolicy: policy.New(base, storageToken), Store: &MemoryStore{},
		WorkerID: "w5-r34j", HomeInitImage: "lab.local/init@sha256:000",
		LonghornNamespace: "longhorn-system", Now: func() time.Time { return time.Now().UTC() }}
	if _, err := ctrl.Reconcile(context.Background()); err != nil { t.Fatalf("reconcile: %v", err) }
	t.Logf("applies=%v", func() []string { var k []string; for x := range api.applies { k = append(k, x) }; return k }())
	state, err := ctrl.Policy.DesiredState(context.Background(), 0); if err != nil { t.Fatal(err) }
	for _, u := range state.Users {
		if u.UserID != owner { continue }
		h := u.Home
		if !h.Ready || !h.Initialized || h.BackendKind != "longhorn" ||
			h.Claim != claim || h.Volume != "lab-home-"+plainUUID(owner)+"-r34" ||
			h.UID == nil || *h.UID != 10000 || h.GID == nil || *h.GID != 10000 ||
			h.HardLimitBytes == nil || *h.HardLimitBytes != 107374182400 {
			t.Fatalf("final Home not READY with migration identity/volume: %+v", h)
		}
		return
	}
	t.Fatal("owner missing from desired state")
}
