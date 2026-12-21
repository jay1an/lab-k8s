package httpapi_test

import (
	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
	"os"
	"testing"
)

func TestR53Joint(t *testing.T) {
	e, _, _, _, _, _ := imageEnv(t)
	token := e.login(t, coder.User{ID: uuid.New(), Username: "r53-review", Status: "active"})
	code, raw, out := readWorkspaceImages(t, e, token)
	if code != 200 || len(out.Items) != 3 {
		t.Fatal(code)
	}
	if err := os.WriteFile(os.Getenv("F")+"/catalog.json", raw, 0600); err != nil {
		t.Fatal(err)
	}
}

func TestR53JointUnavailable(t *testing.T) {
	e, _, _, _, cpu, gpu := imageEnv(t)
	token := e.login(t, coder.User{ID: uuid.New(), Username: "r53-review", Status: "active"})
	e.coder.templateErrors = map[uuid.UUID]error{cpu: os.ErrDeadlineExceeded, gpu: os.ErrDeadlineExceeded}
	code, raw, _ := readWorkspaceImages(t, e, token)
	if code != 503 {
		t.Fatalf("all template reads timed out, expected 503; got %d %s", code, raw)
	}
}
