// Applied with go test -overlay by the local enrollment rehearsal only.
package httpapi_test

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"testing"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func TestStudentContract(t *testing.T) {
	e := newEnv(t)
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
	login(learner, "student-trial")
	if err := e.st.BootstrapAdmin(context.Background(), manager, "manager"); err != nil {
		t.Fatal(err)
	}
	base := "/api/v2/lab/platform/admin/users/" + learner.String() + "/onboarding"
	for i := 0; i < 2; i++ {
		code, _ := e.userDo(t, "POST", base, admin, map[string]any{"username": "student-trial", "profile": "starter"})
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
	for _, u := range state.Users {
		if u.ManagedStudent {
			if u.UserID != learner || u.Home.Ready {
				t.Fatal("wrong managed owner or premature ready")
			}
			rows = append(rows, model.NamespaceStatusRow{CoderUserID: learner, Namespace: u.Namespace, Ready: true, Revision: u.Revision})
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
}
