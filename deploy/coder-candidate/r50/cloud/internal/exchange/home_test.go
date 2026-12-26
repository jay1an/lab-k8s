package exchange

import (
	"context"
	"encoding/json"
	"io"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"syscall"
	"testing"
)

const taskID = "12345678-1234-4321-9876-123456789abc"

func must(t *testing.T, err error) {
	t.Helper()
	if err != nil {
		t.Fatal(err)
	}
}

func personalRequest(s *Server, method, path, content string) *httptest.ResponseRecorder {
	u := url.URL{Path: path}
	r := httptest.NewRequest(method, u.String(), strings.NewReader(content))
	r.SetBasicAuth("nc-1", "token-two")
	if method == "PROPFIND" {
		r.Header.Set("Depth", "1")
	}
	w := httptest.NewRecorder()
	s.Handler().ServeHTTP(w, r)
	return w
}
func TestPersonalViews(t *testing.T) {
	s := healthServer(t, true)
	home := t.TempDir()
	projects, runs := s.Prefix()+"-projects/", s.Prefix()+"-runs/"
	if w := personalRequest(s, "PROPFIND", projects, ""); w.Code != 404 {
		t.Fatal("feature should start disabled")
	}
	s.EnableHome(home)
	for _, path := range []string{projects, runs} {
		r := httptest.NewRequest("PROPFIND", path, nil)
		w := httptest.NewRecorder()
		s.Handler().ServeHTTP(w, r)
		if w.Code != 401 {
			t.Fatal("unauthenticated view", w.Code)
		}
		if w := personalRequest(s, "PROPFIND", path, ""); w.Code != 207 || strings.Count(w.Body.String(), "<D:response>") != 1 {
			t.Fatal("empty view", w.Code, w.Body.String())
		}
	}
	if entries, err := os.ReadDir(home); err != nil || len(entries) > 0 {
		t.Fatal("reading created files")
	}
	verify := func(method, path, body string, status int) string {
		t.Helper()
		w := personalRequest(s, method, path, body)
		if w.Code != status {
			t.Fatalf("%s %s expected %d, got %d %s", method, path, status, w.Code, w.Body.String())
		}
		return w.Body.String()
	}
	dir := "数据 + 代码"
	name := projects + dir + "/train.py"
	verify("MKCOL", projects+dir, "", 201)
	verify("PUT", name, "print(1)", 201)
	orig := filepath.Join(home, "projects", dir, "train.py")
	data, err := os.ReadFile(orig)
	if err != nil || string(data) != "print(1)" {
		t.Fatal(err)
	}
	must(t, os.Chmod(orig, 0700))
	verify("PUT", name, "print(2)", 201)
	if info, err := os.Stat(orig); err != nil || info.Mode().Perm() != 0700 {
		t.Fatal("lost executable bit", err)
	}
	if got := verify("GET", name, "", 200); got != "print(2)" {
		t.Fatal(got)
	}
	verify("PROPPATCH", name, "", 501)
	verify("DELETE", projects+dir, "", 405)
	if _, err := os.Stat(orig); err != nil {
		t.Fatal(err)
	}

	run := filepath.Join(home, "LabRuns", taskID)
	output := filepath.Join(run, "project", "outputs")
	must(t, os.MkdirAll(output, 0700))
	must(t, os.WriteFile(filepath.Join(output, "model.pt"), []byte("trained"), 0600))
	must(t, os.WriteFile(filepath.Join(run, "console.log"), []byte("console"), 0600))
	must(t, os.Mkdir(filepath.Join(home, "LabRuns", "private"), 0700))
	body := verify("PROPFIND", runs, "", 207)
	if !strings.Contains(body, taskID) || strings.Contains(body, "private") {
		t.Fatal(body)
	}
	body = verify("PROPFIND", runs+taskID, "", 207)
	if !strings.Contains(body, "outputs") || strings.Contains(body, "console.log") {
		t.Fatal(body)
	}
	model := runs + taskID + "/outputs/model.pt"
	if verify("GET", model, "", 200) != "trained" {
		t.Fatal("wrong run")
	}
	for _, method := range []string{"PUT", "MKCOL", "PROPPATCH", "DELETE", "LOCK", "COPY", "MOVE"} {
		if w := personalRequest(s, method, model, "changed"); w.Code < 400 {
			t.Fatalf("accepted %s", method)
		}
	}
	if verify("GET", model, "", 200) != "trained" {
		t.Fatal("result changed")
	}
	verify("GET", runs+taskID+"/console.log", "", 404)
	verify("GET", runs+"private/x", "", 404)
	verify("GET", s.Prefix()+"/"+dir+"/train.py", "", 404)
	verify("PUT", s.Prefix()+"/ordinary", "untouched", 201)
	if verify("GET", s.Prefix()+"/ordinary", "", 200) != "untouched" {
		t.Fatal("exchange changed")
	}
}

func TestPersonalFilterAppliedRecursively(t *testing.T) {
	s := healthServer(t, true)
	home := t.TempDir()
	s.EnableHome(home)
	must(t, os.WriteFile(filepath.Join(home, "unlisted"), []byte("private"), 0600))
	for _, test := range []struct{ path, root string }{
		{s.Prefix() + "-projects/demo/", filepath.Join(home, "projects", "demo")},
		{s.Prefix() + "-runs/" + taskID + "/demo/", filepath.Join(home, "LabRuns", taskID, "project", "demo")},
	} {
		base := test.root
		must(t, os.MkdirAll(base, 0700))
		for _, f := range []string{"research/pyvenv.cfg", "another/conda-meta/history", "old/bin/activate", ".git/config", "node_modules/package/index.js", "__pycache__/main.pyc", "env/python", "nested/.secrets/x", "nested/visible.py", "cache/cached", "checkpoints/model.pt", "ssl.key", ".env", "code.pyc"} {
			p := filepath.Join(base, f)
			must(t, os.MkdirAll(filepath.Dir(p), 0700))
			must(t, os.WriteFile(p, []byte("data"), 0600))
		}
		must(t, os.Link(filepath.Join(home, "unlisted"), filepath.Join(base, "alias")))
		must(t, os.Symlink("nested", filepath.Join(base, "inside")))
		must(t, os.Symlink(home, filepath.Join(base, "outside")))
		must(t, syscall.Mkfifo(filepath.Join(base, "pipe"), 0600))
		response := personalRequest(s, "PROPFIND", test.path, "")
		body := response.Body.String()
		if response.Code != 207 || !strings.Contains(body, "checkpoints") || !strings.Contains(body, "nested") {
			t.Fatal(response.Code, body)
		}
		for _, name := range []string{"research", "another", "old", ".git", "node_modules", "__pycache__", "env", "cache", "ssl.key", ".env", "code.pyc", "alias", "inside", "outside", "pipe"} {
			if strings.Contains(body, "/"+name) {
				t.Fatalf("%s visible in %s", name, body)
			}
			for _, method := range []string{"GET", "PROPFIND", "PUT", "MKCOL"} {
				w := personalRequest(s, method, test.path+name, "")
				if w.Code < 400 {
					t.Errorf("unexpected %d for %s %s", w.Code, method, name)
				}
			}
		}
		for _, name := range []string{"nested/.secrets/x", "inside/visible.py", "outside/unlisted", "research/foo", "another/conda-meta/history", "../unlisted", "new\\file", "foo//bar", "./nested", "old/bin/activate"} {
			for _, method := range []string{"GET", "PUT", "MKCOL"} {
				if w := personalRequest(s, method, test.path+name, ""); w.Code < 400 {
					t.Fatalf("accepted %s %s", method, name)
				}
			}
		}
		if got := personalRequest(s, "GET", test.path+"nested/visible.py", ""); got.Code != 200 || got.Body.String() != "data" {
			t.Fatal(got.Code, got.Body.String())
		}
	}
}

func TestPersonalUploadRefusesChangeOrRevocation(t *testing.T) {
	for _, what := range []string{"partial", "revoked", "appeared", "changed", "moved", "became-env", "lost-context"} {
		t.Run(what, func(t *testing.T) {
			home := t.TempDir()
			parent := filepath.Join(home, "projects", "x")
			must(t, os.MkdirAll(parent, 0700))
			p := filepath.Join(parent, "train.py")
			if what != "appeared" {
				must(t, os.WriteFile(p, []byte("keep"), 0600))
			}
			path := writeTestAuth(t, testAuthConfig(true, 2, "token-two"))
			auth, err := NewAuthManager(path)
			must(t, err)
			_, err = auth.StartupConfig()
			must(t, err)
			ctx, cancel := context.WithCancel(context.Background())
			defer cancel()
			state := &requestState{ctx: ctx, generation: 2, auth: auth, method: "PUT", contentLength: 5}
			if what == "partial" {
				state.contentLength = 55
			}
			ctx = context.WithValue(ctx, requestStateKey{}, state)
			f, err := (homeView{home: home}).OpenFile(ctx, "/x/train.py", os.O_CREATE|os.O_TRUNC|os.O_RDWR, 0600)
			must(t, err)
			_, err = io.WriteString(f, "start")
			must(t, err)
			expected := "keep"
			switch what {
			case "revoked":
				b, err := json.Marshal(testAuthConfig(false, 3, "new-token"))
				must(t, err)
				must(t, os.WriteFile(path, b, 0600))
			case "appeared", "changed":
				expected = "workspace"
				must(t, os.WriteFile(p, []byte(expected), 0600))
			case "moved":
				must(t, os.Rename(parent, parent+"-old"))
				must(t, os.Symlink(parent+"-old", parent))
			case "became-env":
				must(t, os.WriteFile(filepath.Join(parent, "pyvenv.cfg"), nil, 0600))
			case "lost-context":
				cancel()
			}
			if err = f.Close(); err == nil {
				t.Fatal("unsafe publish")
			}
			if got, err := os.ReadFile(p); err != nil || string(got) != expected {
				t.Fatal("target changed", err)
			}
			entries, err := os.ReadDir(parent)
			must(t, err)
			for _, entry := range entries {
				if strings.HasPrefix(entry.Name(), ".lab-upload-") {
					t.Fatal("temporary file remained")
				}
			}
		})
	}
}

func TestLonghornExportOwner(t *testing.T) {
	for _, tc := range []struct {
		owner, gid uint32
		mode       os.FileMode
		ok         bool
	}{
		{0, 0, 0777, true}, {31001, 31001, 0700, true}, {31002, 31002, 0777, false},
		{0, 31002, 0777, false}, {0, 0, 0700, false},
	} {
		if homeExportOwner(tc.owner, tc.gid, tc.mode, 31001) != tc.ok {
			t.Errorf("unexpected owner check: %+v", tc)
		}
	}
}

func TestPersonalMountIdentity(t *testing.T) {
	if os.Geteuid() == 0 {
		t.Skip("Home must use a non-root owner")
	}
	home := t.TempDir()
	table := filepath.Join(t.TempDir(), "mountinfo")
	handle := "pvc-" + taskID
	line := "20 15 0:41 / " + home + " rw,relatime - nfs4 192.0.2.1:/" + handle + " rw\n"
	must(t, os.WriteFile(table, []byte(line), 0600))
	must(t, VerifyHomeMount(home, table, handle, os.Geteuid()))
	for _, raw := range []string{line + line, strings.Replace(line, "nfs4", "tmpfs", 1), strings.Replace(line, handle, handle+"-other", 1), strings.Replace(line, "/ ", "/files ", 1), ""} {
		must(t, os.WriteFile(table, []byte(raw), 0600))
		if VerifyHomeMount(home, table, handle, os.Geteuid()) == nil {
			t.Fatal("bad source allowed")
		}
	}
}

func TestHomeRootAndLargeUpload(t *testing.T) {
	s := healthServer(t, true)
	home := t.TempDir()
	s.EnableHome(home)
	path := s.Prefix() + "-projects/dataset + 训练.bin"
	payload := strings.Repeat("abcd", 2<<20) + "end"
	if w := personalRequest(s, "PUT", path, payload); w.Code != 201 {
		t.Fatal(w.Code)
	}
	if w := personalRequest(s, "GET", path, ""); w.Code != 200 || w.Body.String() != payload {
		t.Fatal("large file mismatch")
	}
	if w := personalRequest(s, "PUT", s.Prefix()+"-projects/test.txt", ""); w.Code != 201 {
		t.Fatal("empty file", w.Code)
	}
	data, err := os.ReadFile(filepath.Join(home, "projects", "test.txt"))
	if err != nil || len(data) != 0 {
		t.Fatal("empty file content", err)
	}
	other := t.TempDir()
	must(t, os.Symlink(home, filepath.Join(other, "projects")))
	v := homeView{home: other}
	if _, err := v.Stat(context.Background(), "/projects/test.txt"); err == nil {
		t.Fatal("shadow root")
	}
	if err := v.Mkdir(stateContext("MKCOL", 0, nil, 0), "/unwanted", 0700); err == nil {
		t.Fatal("shadow root write")
	}
}

func TestHomeDisabledAndUnauthorised(t *testing.T) {
	s := healthServer(t, true)
	s.EnableHome(t.TempDir())
	path := s.Prefix() + "-projects/test.py"
	for _, method := range []string{"GET", "PROPFIND", "PUT", "MKCOL"} {
		r := httptest.NewRequest(method, path, nil)
		r.SetBasicAuth("other", "token-two")
		w := httptest.NewRecorder()
		s.Handler().ServeHTTP(w, r)
		if w.Code != 401 {
			t.Fatal(method, w.Code)
		}
	}
	raw, err := json.Marshal(testAuthConfig(false, 2, "token-two"))
	must(t, err)
	must(t, os.WriteFile(s.auth.Path(), raw, 0600))
	if w := personalRequest(s, "PUT", path, "should not exist"); w.Code < 400 {
		t.Fatal(w.Code)
	}
}

func TestProjectsWithoutExchange(t *testing.T) {
	home := t.TempDir()
	cfg := testAuthConfig(true, 2, "token-two")
	auth, err := NewAuthManager(writeTestAuth(t, cfg))
	must(t, err)
	prefix := "/nc-1/11111111111111111111111111111111"
	s, err := NewProjectServer(auth, home, prefix)
	must(t, err)
	for _, path := range []string{prefix, prefix + "/", prefix + "/code", prefix + "-projects/.ssh", prefix + "-other/"} {
		if w := personalRequest(s, "PROPFIND", path, ""); w.Code != 404 {
			t.Fatalf("%s: %d", path, w.Code)
		}
	}
	if w := personalRequest(s, "PROPFIND", prefix+"-projects/", ""); w.Code != 207 {
		t.Fatal(w.Code)
	}
	if w := personalRequest(s, "PUT", prefix+"-projects/train.py", "print('train')"); w.Code != 201 {
		t.Fatal(w.Code)
	}
	b, err := os.ReadFile(filepath.Join(home, "projects", "train.py"))
	must(t, err)
	if string(b) != "print('train')" {
		t.Fatal("not in projects")
	}
	if w := personalRequest(s, "PUT", prefix+"-runs/"+taskID+"/keep", "x"); w.Code != 403 {
		t.Fatal(w.Code)
	}
	if status := requestStatus(t, s.Handler(), prefix+"-projects/train.py"); status != 401 {
		t.Fatal(status)
	}
}
