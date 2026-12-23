// Applied with go test -overlay. The producer is the actual Policy HTTP handler
// backed by a scratch PostgreSQL database and a fake Coder login.
package controller

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"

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

// TestManagedWorkspace is invoked by the Policy test for a single scan. Its
// Policy endpoint is the local Go test server. Only Kubernetes is simulated.
func TestManagedWorkspace(t *testing.T) {
	ctx := t.Context()
	url := os.Getenv("LAB_TEST_API")
	if !strings.HasPrefix(url, "http://127.0.0.1:") {
		t.Fatal("expected a loopback test server")
	}
	api := &fakeKube{applies: map[string]map[string]any{}}
	ctrl := newController(t, api, &fakePolicy{})
	ctrl.Policy = policy.New(url, os.Getenv("LAB_TEST_ROLE"))
	ctrl.PilotOwners = []string{"22222222-2222-4222-8222-222222222222"}
	ctrl.ManagedStudents = true
	ctrl.ReleaseAfterMisses = 2
	ctrl.Now = time.Now

	stage := os.Getenv("LAB_TEST_STAGE")
	switch stage {
	case "running":
		state, err := ctrl.Policy.DesiredState(ctx, 0)
		if err != nil {
			t.Fatal(err)
		}
		api.pods = []map[string]any{studentPod(t, state)}
	case "first-miss", "confirmed":
		data, err := os.ReadFile("controller.json")
		if err != nil {
			t.Fatal(err)
		}
		var state State
		if err = json.Unmarshal(data, &state); err != nil {
			t.Fatal(err)
		}
		if err = ctrl.Store.Save(ctx, state); err != nil {
			t.Fatal(err)
		}
	default:
		t.Fatalf("unexpected scan %q", stage)
	}
	status, err := ctrl.Reconcile(ctx)
	if err != nil || len(status) != 1 || !status[0].Ready {
		t.Fatalf("student namespace %v, %v", status, err)
	}
	stats := ctrl.Stats()
	var expectedReleases int64
	if stage == "confirmed" {
		expectedReleases = 1
	}
	if stats.Releases != expectedReleases || stats.UnconfirmedReleases != 0 || stats.ListFailures != 0 || stats.StaleSkipped != 0 {
		t.Fatalf("unexpected %s scan: %+v", stage, stats)
	}
	saved, err := ctrl.Store.Load(ctx)
	if err != nil {
		t.Fatal(err)
	}
	data, err := json.Marshal(saved)
	if err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile("controller.json", data, 0600); err != nil {
		t.Fatal(err)
	}
}

func studentPod(t *testing.T, state policy.DesiredState) map[string]any {
	t.Helper()
	for _, user := range state.Users {
		if !user.ManagedStudent {
			continue
		}
		if !user.Home.Ready || user.Exchange != nil || user.SSD != nil || len(user.Workspaces) != 1 {
			t.Fatal("unexpected workspace visibility")
		}
		ws := user.Workspaces[0]
		if ws.ID != os.Getenv("LAB_TEST_WORKSPACE") || ws.ReservationID != os.Getenv("LAB_TEST_RESERVATION") ||
			ws.BuildID == "" || ws.Pool != "cpu" || ws.CPUMillicores != 1000 || ws.MemoryBytes != 2<<30 || ws.GPUStandard+ws.GPUPremium != 0 {
			t.Fatalf("unexpected build %+v", ws)
		}
		return map[string]any{
			"metadata": map[string]any{"name": "first", "namespace": user.Namespace, "uid": ws.BuildID,
				"labels": map[string]any{project.WorkspaceIDLabel: ws.ID, "lab.example/build-id": ws.BuildID,
					"lab.example/reservation-id": ws.ReservationID, "lab.example/spec-revision": strconv.FormatInt(ws.SpecRevision, 10)}},
			"spec": map[string]any{"containers": []any{map[string]any{"name": "dev", "resources": map[string]any{
				"requests": map[string]any{"cpu": "1", "memory": "2Gi"}}}}},
			"status": map[string]any{"phase": "Running"},
		}
	}
	t.Fatal("managed student missing from running state")
	return nil
}
