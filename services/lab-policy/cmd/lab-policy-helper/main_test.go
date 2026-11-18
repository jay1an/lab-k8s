package main

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"log/slog"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/httpapi"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/testdb"
)

// fakeCoder is a real HTTP-free stub for the Lab API side; the helper talks to
// Lab API over real HTTP, and Lab API talks to this stub.
type fakeCoder struct {
	ws     map[uuid.UUID]coder.Workspace
	builds map[uuid.UUID]coder.Build
	params map[uuid.UUID][]coder.Parameter
}

func (f *fakeCoder) ValidateSession(ctx context.Context, token string) (coder.User, error) {
	return coder.User{}, coder.ErrUnauthorized
}
func (f *fakeCoder) Workspace(ctx context.Context, id uuid.UUID) (coder.Workspace, error) {
	w, ok := f.ws[id]
	if !ok {
		return coder.Workspace{}, coder.ErrNotFound
	}
	return w, nil
}
func (f *fakeCoder) WorkspaceIncludingDeleted(ctx context.Context, id uuid.UUID) (coder.Workspace, error) {
	return f.Workspace(ctx, id)
}
func (f *fakeCoder) Build(ctx context.Context, id uuid.UUID) (coder.Build, error) {
	b, ok := f.builds[id]
	if !ok {
		return coder.Build{}, coder.ErrNotFound
	}
	return b, nil
}
func (f *fakeCoder) TemplateVersion(ctx context.Context, id uuid.UUID) (coder.TemplateVersion, error) {
	return coder.TemplateVersion{}, coder.ErrNotFound
}
func (f *fakeCoder) BuildParameters(ctx context.Context, id uuid.UUID) ([]coder.Parameter, error) {
	p, ok := f.params[id]
	if !ok {
		return nil, coder.ErrNotFound
	}
	return p, nil
}

var helperBin string

func TestMain(m *testing.M) {
	dir, err := os.MkdirTemp("", "helper-bin")
	if err != nil {
		panic(err)
	}
	defer os.RemoveAll(dir)
	helperBin = filepath.Join(dir, "lab-policy-helper")
	cmd := exec.Command("go", "build", "-o", helperBin, ".")
	cmd.Stderr = os.Stderr
	if err := cmd.Run(); err != nil {
		panic(err)
	}
	os.Exit(m.Run())
}

type fixture struct {
	url, token string
	subject    uuid.UUID
	ws, build  uuid.UUID
	tpl        uuid.UUID
}

func setup(t *testing.T, ready bool) *fixture {
	t.Helper()
	st := testdb.Open(t)
	testdb.Truncate(t, st)
	ctx := context.Background()
	u, ws, build, tpl := uuid.New(), uuid.New(), uuid.New(), uuid.New()
	if _, err := st.EnsureSubject(ctx, u, "alice", ""); err != nil {
		t.Fatal(err)
	}
	if err := st.EnsurePool(ctx, model.Pool{ID: model.PoolCPU, DisplayName: "CPU", Open: true, GPUModel: "none"}); err != nil {
		t.Fatal(err)
	}
	if err := st.MapTemplate(ctx, tpl, model.PoolCPU); err != nil {
		t.Fatal(err)
	}
	if ready {
		h, err := st.GetHome(ctx, u)
		if err != nil {
			t.Fatal(err)
		}
		h.Status = model.HomeReady
		limit := int64(10 << 30)
		h.HardLimitBytes = &limit
		h.Enforce = "project_quota"
		if _, err := st.UpdateHome(ctx, *h, uuid.Nil); err != nil {
			t.Fatal(err)
		}
	}
	fc := &fakeCoder{
		ws:     map[uuid.UUID]coder.Workspace{ws: {ID: ws, OwnerID: u, TemplateID: tpl, Name: "alice-dev"}},
		builds: map[uuid.UUID]coder.Build{build: {ID: build, WorkspaceID: ws, TemplateVersionID: uuid.New()}},
		params: map[uuid.UUID][]coder.Parameter{build: {
			{Name: "cpu", Value: "1"}, {Name: "memory", Value: "2"},
			{Name: "gpu_count", Value: "0"}, {Name: "scratch_gib", Value: "0"},
		}},
	}
	s := &httpapi.Server{Store: st, Coder: fc, Tokens: map[string]string{"test-provisioner-token-0001": "provisioner"},
		CSRFKey: []byte("test-key-0123456789abcdef0123456789"), Logger: slog.New(slog.NewTextHandler(io.Discard, nil))}
	srv := httptest.NewServer(s.InternalHandler())
	t.Cleanup(srv.Close)
	return &fixture{url: srv.URL, token: "test-provisioner-token-0001", subject: u, ws: ws, build: build, tpl: tpl}
}

func runHelper(t *testing.T, f *fixture, stdin map[string]string) (int, string, string) {
	t.Helper()
	raw, _ := json.Marshal(stdin)
	cmd := exec.Command(helperBin)
	cmd.Env = append(os.Environ(),
		"LAB_POLICY_INTERNAL_URL="+f.url,
		"LAB_POLICY_PROVISIONER_TOKEN="+f.token,
		"CODER_WORKSPACE_ID="+f.ws.String(),
		"CODER_WORKSPACE_BUILD_ID="+f.build.String(),
	)
	cmd.Stdin = bytes.NewReader(raw)
	var out, errb bytes.Buffer
	cmd.Stdout, cmd.Stderr = &out, &errb
	err := cmd.Run()
	code := 0
	if err != nil {
		if ee, ok := err.(*exec.ExitError); ok {
			code = ee.ExitCode()
		} else {
			t.Fatalf("run helper: %v", err)
		}
	}
	return code, out.String(), errb.String()
}

func TestHelperAdmitsAndPrintsStrings(t *testing.T) {
	f := setup(t, true)
	code, out, errs := runHelper(t, f, map[string]string{
		"owner_id": f.subject.String(), "template_id": f.tpl.String(),
		"workspace_name": "alice-dev", "transition": "start",
	})
	if code != 0 {
		t.Fatalf("helper exit %d: %s", code, errs)
	}
	var result map[string]string
	if err := json.Unmarshal([]byte(out), &result); err != nil {
		t.Fatalf("helper stdout is not a map[string]string: %v (%s)", err, out)
	}
	if result["allow"] != "true" {
		t.Fatalf("allow = %q", result["allow"])
	}
	if _, err := uuid.Parse(result["reservation_id"]); err != nil {
		t.Fatalf("reservation_id not a uuid: %q", result["reservation_id"])
	}
}

func TestHelperRefusesWhenHomeNotReady(t *testing.T) {
	f := setup(t, false)
	code, out, errs := runHelper(t, f, map[string]string{
		"owner_id": f.subject.String(), "template_id": f.tpl.String(),
		"workspace_name": "alice-dev", "transition": "start",
	})
	if code == 0 {
		t.Fatalf("helper should fail closed when policy denies; stdout=%s", out)
	}
	if !strings.Contains(errs, "HOME_NOT_READY") {
		t.Fatalf("stderr = %s", errs)
	}
}

func TestHelperFailsWhenServiceUnreachable(t *testing.T) {
	f := setup(t, true)
	f.url = "http://127.0.0.1:1"
	code, out, _ := runHelper(t, f, map[string]string{
		"owner_id": f.subject.String(), "template_id": f.tpl.String(),
		"workspace_name": "alice-dev", "transition": "start",
	})
	if code == 0 {
		t.Fatalf("unreachable policy service must fail the helper; stdout=%s", out)
	}
}
