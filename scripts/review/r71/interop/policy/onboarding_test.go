// Applied with go test -overlay by the local enrollment rehearsal only.
package httpapi_test

import (
	"context"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/httpapi"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func TestStudentContract(t *testing.T) {
	e, cpu, _, _, _, _ := imageEnv(t)
	e.srv.PilotOwners = []uuid.UUID{uuid.New()}
	e.srv.StudentEnrollment = true
	e.srv.ProvisionerNamespace = "lab-coder-official"
	e.srv.ProvisionerSA = "provisioner-test"
	e.srv.CoderNamespace = "lab-coder-official"
	e.srv.CoderServicePort = 3000
	manager, learner := uuid.New(), uuid.New()
	login := func(id uuid.UUID, name string) string {
		token := e.login(t, coder.User{ID: id, Username: name, Status: "active"})
		if code, _ := e.userDo(t, "GET", "/api/v2/lab/platform/me", token, nil); code != 200 {
			t.Fatalf("login %d", code)
		}
		return token
	}
	admin := login(manager, "manager")
	// Use a numeric student identifier all the way through disk setup
	// and the first CPU workspace create / restart admission.
	const studentName = "2026100299"
	student := login(learner, studentName)
	if err := e.st.BootstrapAdmin(context.Background(), manager, "manager"); err != nil {
		t.Fatal(err)
	}
	base := "/api/v2/lab/platform/admin/users/" + learner.String() + "/onboarding"
	for i := 0; i < 2; i++ {
		code, _ := e.userDo(t, "POST", base, admin, map[string]any{"username": studentName, "profile": "starter"})
		if code != 202 {
			t.Fatalf("enroll %d", code)
		}
	}
	code, raw := e.serviceDo(t, "GET", "/internal/v1/runtime/desired-state", runtimeToken, nil)
	var state store.DesiredState
	if code != 200 || json.Unmarshal(raw, &state) != nil {
		t.Fatal("invalid desired state")
	}
	var rows []model.NamespaceStatusRow
	var home store.HomeProjection
	for _, u := range state.Users {
		if u.ManagedStudent {
			if u.UserID != learner || u.Home.Ready {
				t.Fatal("wrong managed owner or premature ready")
			}
			rows = append(rows, model.NamespaceStatusRow{CoderUserID: learner, Namespace: u.Namespace, Ready: true, Revision: u.Revision})
			home = u.Home
		}
	}
	if len(rows) != 1 {
		t.Fatal("wrong managed user count")
	}
	code, _ = e.serviceDo(t, "POST", "/internal/v1/runtime/namespaces", runtimeToken, map[string]any{"statuses": rows})
	if code != 202 {
		t.Fatalf("report %d", code)
	}
	code, data := e.serviceDo(t, "POST", "/internal/v1/storage/tasks/claim", storageToken, map[string]any{"worker_id": "trial", "backend_kind": "longhorn"})
	var task struct {
		Task *model.StorageTask `json:"task"`
	}
	if code != 200 || json.Unmarshal(data, &task) != nil || task.Task == nil || task.Task.CoderUserID != learner || task.Task.QuotaBytes != 20<<30 {
		t.Fatal("missing or unexpected new disk task")
	}
	// Persist only responses from this process's isolated PostgreSQL schema.
	dir := os.Getenv("LAB_STUDENT_TRIAL_DIR")
	if dir == "" {
		t.Fatal("use student_home.py")
	}
	for name, value := range map[string][]byte{"desired.json": raw, "task.json": data} {
		if err := os.WriteFile(filepath.Join(dir, name), value, 0600); err != nil {
			t.Fatal(err)
		}
	}
	confirmStudentDisk(t, e, *task.Task, home)
	testFirstCPU(t, e, student, learner, cpu, home, dir)
}

// The storage service and Coder are simulated. Policy handles the same leases,
// owner checks, budget transactions and HTTP responses as a real first build.
func confirmStudentDisk(t *testing.T, e *env, task model.StorageTask, home store.HomeProjection) {
	t.Helper()
	if home.UID == nil || home.GID == nil || task.Namespace != home.Namespace {
		t.Fatal("missing registered student identity")
	}
	path := "/internal/v1/storage/tasks/" + task.TaskID.String()
	pvc := uuid.NewString()
	volume := "pvc-" + pvc
	init := map[string]any{"owner_id": task.CoderUserID, "attempt": task.Attempt, "lease_id": task.LeaseID,
		"pvc_uid": pvc, "uid": *home.UID, "gid": *home.GID}
	if code, body := e.serviceDo(t, "POST", path+"/init", storageToken, init); code != 200 {
		t.Fatalf("init %d %s", code, body)
	}
	report := map[string]any{"task_id": task.TaskID, "coder_user_id": task.CoderUserID, "namespace": task.Namespace,
		"attempt": task.Attempt, "lease_id": task.LeaseID, "worker_id": task.WorkerID, "status": "READY",
		"claim": home.Claim, "volume": volume, "uid": *home.UID, "gid": *home.GID, "hard_limit_bytes": task.QuotaBytes,
		"enforce": "longhorn", "namespace_ready": true, "home_ready": true, "backend_kind": "longhorn",
		"longhorn": map[string]any{"storage_class": "lab-home-longhorn", "csi_driver": "driver.longhorn.io",
			"pvc_uid": pvc, "pv_name": volume, "access_mode": "RWX", "bound": true, "capacity_bytes": task.QuotaBytes, "filesystem": "ext4"}}
	if code, body := e.serviceDo(t, "POST", path+"/report", storageToken, report); code != 200 {
		t.Fatalf("report %d %s", code, body)
	}
}

func checkStudentCapacity(t *testing.T, e *env, token string, workspaces int64) {
	t.Helper()
	code, raw := e.userDo(t, "GET", "/api/v2/lab/platform/me", token, nil)
	var me httpapi.PublicMe
	if code != 200 || json.Unmarshal(raw, &me) != nil || me.Subject.IsAdmin || me.Home.Status != "READY" || !me.Home.Quota.Configured {
		t.Fatalf("student cannot use personal disk (HTTP %d)", code)
	}
	limits := me.Usage.Limits
	if limits.MaxWorkspaces == nil || *limits.MaxWorkspaces != 1 || limits.GPUStandard == nil || *limits.GPUStandard != 0 ||
		limits.GPUPremium == nil || *limits.GPUPremium != 0 || limits.ScratchBytes == nil || *limits.ScratchBytes != 0 {
		t.Fatal("unexpected grants on starter profile")
	}
	if !slices.ContainsFunc(me.Pools, func(p httpapi.PublicPool) bool {
		return p.ID == model.PoolCPU && p.Open && !slices.Contains(p.RequiresApprovalFor, me.Subject.Tier)
	}) {
		t.Fatal("no direct CPU access")
	}
	used, held := me.Usage.Usage, me.Usage.Reserved
	if used.Workspaces == nil || *used.Workspaces != workspaces || used.CPUMillicores == nil || *used.CPUMillicores != 1000*workspaces ||
		used.MemoryBytes == nil || *used.MemoryBytes != workspaces*(2<<30) || held.Workspaces == nil || *held.Workspaces != 0 ||
		held.CPUMillicores == nil || *held.CPUMillicores != 0 || held.MemoryBytes == nil || *held.MemoryBytes != 0 {
		t.Fatalf("usage did not settle at %d workspaces", workspaces)
	}
}

func testFirstCPU(t *testing.T, e *env, token string, user uuid.UUID, cpu imageFixture, home store.HomeProjection, dir string) {
	t.Helper()
	checkStudentCapacity(t, e, token, 0)
	code, _, images := readWorkspaceImages(t, e, token)
	environment := ""
	for _, image := range images.Items {
		if image.Pool == "cpu" && image.TemplateVersionID == cpu.tplVersion.String() && image.Default {
			environment = image.Environment
		}
	}
	if code != 200 || environment == "" {
		t.Fatal("no default CPU option for new student")
	}
	if err := e.st.MapTemplate(context.Background(), cpu.tplID, model.PoolCPU); err != nil {
		t.Fatal(err)
	}
	workspace := uuid.New()
	e.coder.ws[workspace] = coder.Workspace{ID: workspace, OwnerID: user, TemplateID: cpu.tplID, Name: "first"}
	for _, transition := range []string{"create", "start"} {
		build := uuid.New()
		e.coder.builds[build] = coder.Build{ID: build, WorkspaceID: workspace, TemplateVersionID: cpu.tplVersion, Transition: "start"}
		e.coder.params[build] = []coder.Parameter{
			{Name: "environment", Value: environment}, {Name: "cpu", Value: "1"}, {Name: "memory", Value: "2"},
			{Name: "gpu_count", Value: "0"}, {Name: "host", Value: "auto"},
		}
		code, body := e.serviceDo(t, "POST", "/internal/v1/workspaces/admit", provisionerToken, map[string]any{
			"api_version": "lab.internal/v1", "kind": "WorkspaceAdmitRequest", "coder_user_id": user,
			"workspace_id": workspace, "template_id": cpu.tplID, "template_version_id": cpu.tplVersion,
			"build_id": build, "transition": transition,
		})
		var a struct {
			Allow       bool
			Reservation model.Reservation
			Claim       string `json:"home_claim"`
			UID         int
			GID         int
			Exchange    any
			GPU         any
			SSD         any
		}
		if code != 200 || json.Unmarshal(body, &a) != nil || !a.Allow || a.Reservation.ID == uuid.Nil || a.Claim != home.Claim ||
			a.UID != *home.UID || a.GID != *home.GID || a.Exchange != nil || a.SSD != nil || a.GPU != nil {
			t.Fatalf("%s: %d %s", transition, code, body)
		}
		runAndStop(t, e, token, a.Reservation, dir)
	}
}

func runAndStop(t *testing.T, e *env, token string, r model.Reservation, dir string) {
	t.Helper()
	if r.BuildID == nil || r.SpecRevision < 1 || r.Spec.CPUMillicores != 1000 || r.Spec.MemoryBytes != 2<<30 {
		t.Fatal("invalid binding or selected resources")
	}
	namespace := model.NamespaceFor(r.SubjectID)
	code, body := e.serviceDo(t, "POST", "/internal/v1/admission/decide", runtimeToken, map[string]any{
		"api_version": "lab.internal/v1", "kind": "AdmissionDecisionRequest",
		"subject": map[string]any{"user_id": r.SubjectID, "namespace": namespace, "workspace_id": r.WorkspaceID,
			"build_id": r.BuildID, "reservation_id": r.ID, "spec_revision": r.SpecRevision},
		"request": map[string]any{"uid": uuid.NewString(), "operation": "CREATE", "kind": "Deployment", "name": "first",
			"pool": "cpu", "cpu_millicores": 1000, "memory_bytes": 2 << 30, "gpu_count": 0, "containers": 1},
	})
	var decision struct{ Allow bool }
	if code != 200 || json.Unmarshal(body, &decision) != nil || !decision.Allow {
		t.Fatalf("decision %d %s", code, body)
	}
	// Keep this actual Policy server and ledger alive across three clean
	// controller processes. Only the persisted JSON can bridge the restart.
	for _, scan := range []struct {
		stage string
		used  int64
	}{{"running", 1}, {"first-miss", 1}, {"confirmed", 0}} {
		ctx, cancel := context.WithTimeout(t.Context(), 20*time.Second)
		cmd := exec.CommandContext(ctx, filepath.Join(dir, "runtime.test"), "-test.run=^TestManagedWorkspace$", "-test.v")
		cmd.Dir = dir
		cmd.Env = []string{"LAB_TEST_API=" + e.internal.URL, "LAB_TEST_ROLE=" + runtimeToken,
			"LAB_TEST_WORKSPACE=" + r.WorkspaceID.String(), "LAB_TEST_RESERVATION=" + r.ID.String(), "LAB_TEST_STAGE=" + scan.stage}
		output, err := cmd.CombinedOutput()
		cancel()
		if err != nil {
			t.Fatalf("controller %s: %v\n%s", scan.stage, err, output)
		}
		checkStudentCapacity(t, e, token, scan.used)
	}
}
