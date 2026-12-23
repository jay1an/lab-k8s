// Applied with go test -overlay. The producer is the actual Policy HTTP handler
// backed by a scratch PostgreSQL database and a fake Coder login.
package controller

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"testing"

	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

func TestStudentContract(t *testing.T) {
	dir := os.Getenv("LAB_STUDENT_TRIAL_DIR")
	if dir == "" {
		t.Fatal("use student_home.py")
	}
	load := func(name string, value any) {
		raw, err := os.ReadFile(filepath.Join(dir, name))
		if err != nil {
			t.Fatal(err)
		}
		if err = json.Unmarshal(raw, value); err != nil {
			t.Fatal(err)
		}
	}
	var state policy.DesiredState
	var task struct {
		Task policy.HomeTask `json:"task"`
	}
	load("desired.json", &state)
	load("task.json", &task)
	if err := state.Validate(); err != nil {
		t.Fatal(err)
	}
	api := &fakeKube{applies: map[string]map[string]any{}}
	ctrl := newController(t, api, &fakePolicy{state: state})
	ctrl.ManagedStudents = true
	ctrl.PilotOwners = []string{"22222222-2222-4222-8222-222222222222"}
	status, err := ctrl.Reconcile(context.Background())
	work := &task.Task
	if err != nil || len(status) != 1 || !status[0].Ready || status[0].UserID != work.CoderUserID || work.WorkerID != "trial" || work.TaskID == "" || work.Attempt < 1 {
		t.Fatalf("namespace or task mismatch: %v", err)
	}
	var home policy.HomeProjection
	for _, u := range state.Users {
		if u.ManagedStudent && u.UserID == work.CoderUserID {
			home = u.Home
		}
	}
	if home.UID == nil || home.GID == nil || *home.UID != *home.GID || *home.UID < 200000 || work.Namespace != home.Namespace || home.Claim != policy.HomeClaimFor(work.CoderUserID) {
		t.Fatal("unexpected synthetic identity")
	}
	base := "/api/v1/namespaces/" + work.Namespace
	pvc := api.applied(base + "/persistentvolumeclaims/" + home.Claim)
	labels := nestedMap(nestedMap(pvc, "metadata"), "labels")
	spec := nestedMap(pvc, "spec")
	if labels[project.HomeDailyLabel] != "enabled" || labels[project.RecurringSource] != "enabled" || spec["storageClassName"] != "lab-home-longhorn" ||
		nestedMap(nestedMap(spec, "resources"), "requests")["storage"] != "21474836480" {
		t.Fatal("unexpected initial Home")
	}
	hard := nestedMap(nestedMap(api.applied(base+"/resourcequotas/lab-runtime-budget"), "spec"), "hard")
	if hard["pods"] != "2" || hard["limits.nvidia.com/gpu"] != "0" || hard["requests.storage"] != "21474836480" {
		t.Fatalf("unexpected projected resources %+v", hard)
	}
	uid := os.Getenv("LAB_STUDENT_TRIAL_PVC_UID")
	if uid == "" {
		uid = "fixture-claim"
	}
	_, pod := HomeInitPodObject("image-from-live-deployment", work, home.Claim, uid, work.Namespace, *home.UID, *home.GID)
	if !homeInitPodMatches(pod, work, home.Claim, uid, *home.UID, *home.GID, "image-from-live-deployment") {
		t.Fatal("initialization mismatches task")
	}
	for name, value := range map[string]any{"home.json": pvc, "init.json": pod} {
		data, err := json.Marshal(value)
		if err != nil {
			t.Fatal(err)
		}
		if err = os.WriteFile(filepath.Join(dir, name), data, 0600); err != nil {
			t.Fatal(err)
		}
	}
}
