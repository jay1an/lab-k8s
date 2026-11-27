package controller

import (
	"context"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/policy"
)

func TestHomeTaskRunsControlledInitBeforeReady(t *testing.T) {
	s := homeTaskState()
	s.Users[0].Home.Initialized = false
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: homeTaskObjects(testUser, 1<<30, "Bound")}
	const image = "lab.local/home-init@sha256:0000000000000000000000000000000000000000000000000000000000000000"
	task := &policy.HomeTask{TaskID: "task-1", CoderUserID: testUser, Namespace: testNS,
		QuotaBytes: 1 << 30, Attempt: 2, LeaseID: "lease-2"}
	name, pod := HomeInitPodObject(image, task, policy.HomeClaimFor(testUser), "pvc-uid", testNS, 10001, 10001)
	pod["status"] = map[string]any{"phase": "Succeeded"}
	api.getObjects["/api/v1/namespaces/"+testNS+"/pods/"+name] = pod
	p := &fakePolicy{state: s, homeTask: task}
	ctrl := newController(t, api, p)
	ctrl.StoragePolicy = ctrl.Policy
	ctrl.WorkerID = "w3"
	ctrl.HomeInitImage = image
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if len(p.homeInitBodies) != 1 || p.homeInitBodies[0]["pvc_uid"] != "pvc-uid" ||
		p.homeInitBodies[0]["attempt"] != float64(2) {
		t.Fatalf("init request = %+v", p.homeInitBodies)
	}
	if len(p.homeReports) != 1 || p.homeReports[0].Status != "READY" {
		t.Fatalf("final READY after init = %+v", p.homeReports)
	}
}

func TestHomeTaskWaitsForInitPod(t *testing.T) {
	s := homeTaskState()
	s.Users[0].Home.Initialized = false
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: homeTaskObjects(testUser, 1<<30, "Bound")}
	const image = "lab.local/home-init@sha256:0000000000000000000000000000000000000000000000000000000000000000"
	task := &policy.HomeTask{TaskID: "task-1", CoderUserID: testUser, Namespace: testNS,
		QuotaBytes: 1 << 30, Attempt: 1, LeaseID: "lease-1"}
	name, pod := HomeInitPodObject(image, task, policy.HomeClaimFor(testUser), "pvc-uid", testNS, 10001, 10001)
	pod["status"] = map[string]any{"phase": "Running"}
	api.getObjects["/api/v1/namespaces/"+testNS+"/pods/"+name] = pod
	p := &fakePolicy{state: s, homeTask: task}
	ctrl := newController(t, api, p)
	ctrl.StoragePolicy = ctrl.Policy
	ctrl.WorkerID = "w3"
	ctrl.HomeInitImage = image
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if len(p.homeInitBodies) != 0 || len(p.homeReports) != 0 {
		t.Fatalf("running init must stay pending: %+v %+v", p.homeInitBodies, p.homeReports)
	}
}

func TestHomeTaskRetainsValidLeaseAcrossReconciles(t *testing.T) {
	s := homeTaskState()
	api := &fakeKube{applies: map[string]map[string]any{}}
	pending := homeTaskObjects(testUser, 1<<30, "Pending")
	api.getObjects = pending
	p := &fakePolicy{state: s, homeTask: &policy.HomeTask{TaskID: "task-1", CoderUserID: testUser,
		Namespace: testNS, QuotaBytes: 1 << 30, Attempt: 1, LeaseID: "lease-1",
		LeasedUntil: func() *time.Time { v := time.Date(2026, 11, 14, 1, 0, 0, 0, time.UTC); return &v }()}}
	ctrl := newController(t, api, p)
	ctrl.StoragePolicy = ctrl.Policy
	ctrl.WorkerID = "w3"
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if p.homeTaskClaims != 1 || len(p.homeReports) != 0 {
		t.Fatalf("first pending scan: claims=%d reports=%+v", p.homeTaskClaims, p.homeReports)
	}
	// The queue now has no new task; the valid retained lease must continue to
	// observe the same PVC instead of waiting for it to expire.
	p.mu.Lock()
	p.homeTask = nil
	p.mu.Unlock()
	api.mu.Lock()
	api.getObjects = homeTaskObjects(testUser, 1<<30, "Bound")
	api.mu.Unlock()
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if p.homeTaskClaims != 1 {
		t.Fatalf("a valid retained lease was re-claimed: claims=%d", p.homeTaskClaims)
	}
	if len(p.homeReports) != 1 || p.homeReports[0].Status != "READY" {
		t.Fatalf("retained task did not report observed READY: %+v", p.homeReports)
	}
}

func TestExpiredHomeLeaseReclaimsFreshAttempt(t *testing.T) {
	s := homeTaskState()
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: homeTaskObjects(testUser, 1<<30, "Pending")}
	expired := time.Date(2026, 11, 14, 0, 31, 0, 0, time.UTC)
	current := time.Date(2026, 11, 14, 1, 0, 0, 0, time.UTC)
	first := &policy.HomeTask{TaskID: "task-1", CoderUserID: testUser, Namespace: testNS,
		QuotaBytes: 1 << 30, Attempt: 1, LeaseID: "lease-1", LeasedUntil: &expired}
	second := &policy.HomeTask{TaskID: "task-1", CoderUserID: testUser, Namespace: testNS,
		QuotaBytes: 1 << 30, Attempt: 2, LeaseID: "lease-2", LeasedUntil: &current}
	p := &fakePolicy{state: s, homeTask: first, homeTaskNext: second}
	ctrl := newController(t, api, p)
	ctrl.StoragePolicy = ctrl.Policy
	ctrl.WorkerID = "w3"
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if p.homeTaskClaims != 1 {
		t.Fatalf("first claim = %d", p.homeTaskClaims)
	}
	ctrl.Now = func() time.Time { return time.Date(2026, 11, 14, 0, 32, 0, 0, time.UTC) }
	api.mu.Lock()
	api.getObjects = homeTaskObjects(testUser, 1<<30, "Bound")
	api.mu.Unlock()
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if p.homeTaskClaims != 2 {
		t.Fatalf("expired lease was not reclaimed: claims=%d", p.homeTaskClaims)
	}
	if len(p.homeReports) != 1 || p.homeReports[0].Attempt != 2 || p.homeReports[0].LeaseID != "lease-2" {
		t.Fatalf("reclaimed report used stale attempt/lease: %+v", p.homeReports)
	}
}

func TestMissingInitPodIsCreatedAndObserved(t *testing.T) {
	s := homeTaskState()
	s.Users[0].Home.Initialized = false
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: homeTaskObjects(testUser, 1<<30, "Bound")}
	const image = "lab.local/home-init@sha256:0000000000000000000000000000000000000000000000000000000000000000"
	task := &policy.HomeTask{TaskID: "task-create", CoderUserID: testUser, Namespace: testNS,
		QuotaBytes: 1 << 30, Attempt: 1, LeaseID: "lease-create"}
	name, _ := HomeInitPodObject(image, task, policy.HomeClaimFor(testUser), "pvc-uid", testNS, 10001, 10001)
	api.applyHook = func(path string, body map[string]any) {
		if strings.Contains(path, "/pods/") {
			body["status"] = map[string]any{"phase": "Succeeded"}
			api.getObjects[path] = body
		}
	}
	p := &fakePolicy{state: s, homeTask: task}
	ctrl := newController(t, api, p)
	ctrl.StoragePolicy = ctrl.Policy
	ctrl.WorkerID = "w3"
	ctrl.HomeInitImage = image
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if api.applied("/api/v1/namespaces/"+testNS+"/pods/"+name) == nil {
		t.Fatal("missing init Pod was not created")
	}
	if len(p.homeInitBodies) != 1 || len(p.homeReports) != 1 || p.homeReports[0].Status != "READY" {
		t.Fatalf("created init Pod was not observed to READY: %+v %+v", p.homeInitBodies, p.homeReports)
	}
}

func TestWrongExistingInitPodIsNotAdopted(t *testing.T) {
	api := &fakeKube{applies: map[string]map[string]any{}}
	const image = "lab.local/home-init@sha256:0000000000000000000000000000000000000000000000000000000000000000"
	task := &policy.HomeTask{TaskID: "task-1", CoderUserID: testUser, Namespace: testNS,
		Attempt: 1, LeaseID: "lease-1"}
	name, pod := HomeInitPodObject(image, task, policy.HomeClaimFor(testUser), "pvc-current", testNS, 10001, 10001)
	pod["metadata"].(map[string]any)["labels"].(map[string]any)["lab.example/pvc-uid"] = "pvc-other"
	api.getObjects = map[string]map[string]any{"/api/v1/namespaces/" + testNS + "/pods/" + name: pod}
	p := &fakePolicy{}
	ctrl := newController(t, api, p)
	ctrl.StoragePolicy = ctrl.Policy
	ctrl.HomeInitImage = image
	if _, err := ctrl.ensureHomeInit(context.Background(), task, policy.HomeClaimFor(testUser),
		"pvc-current", testNS, 10001, 10001); err == nil {
		t.Fatal("a Pod for another PVC instance must not be adopted")
	}
	if len(api.applies) != 0 || len(p.homeInitBodies) != 0 {
		t.Fatalf("wrong existing Pod was re-applied or reported: applies=%v init=%v", api.applies, p.homeInitBodies)
	}
}

func TestHomeInitScriptCreatesAndRemovesOwnedProbe(t *testing.T) {
	if os.Geteuid() == 0 {
		t.Skip("non-root probe test")
	}
	pod := func() map[string]any {
		const image = "lab.local/home-init@sha256:0000000000000000000000000000000000000000000000000000000000000000"
		task := &policy.HomeTask{TaskID: "task-script", CoderUserID: testUser, Namespace: testNS, Attempt: 1}
		_, pod := HomeInitPodObject(image, task, "home-claim", "pvc-uid", testNS, int64(os.Getuid()), int64(os.Getgid()))
		return pod
	}()
	command := pod["spec"].(map[string]any)["containers"].([]any)[0].(map[string]any)["command"].([]any)
	script := command[2].(string)
	dir := t.TempDir()
	existing := filepath.Join(dir, "keep.txt")
	if err := os.WriteFile(existing, []byte("keep"), 0o600); err != nil {
		t.Fatal(err)
	}
	script = strings.ReplaceAll(script, "/home", dir)
	out, err := exec.Command("/bin/sh", "-c", script).CombinedOutput()
	if err != nil {
		t.Fatalf("init script failed: %v %s", err, out)
	}
	if data, err := os.ReadFile(existing); err != nil || string(data) != "keep" {
		t.Fatalf("existing file changed: %q %v", data, err)
	}
	dev := filepath.Join(dir, "dev")
	info, err := os.Stat(dev)
	if err != nil || info.Mode().Perm() != 0o700 {
		t.Fatalf("new dev must be 0700: %v %v", info, err)
	}
	if stat, ok := info.Sys().(*syscall.Stat_t); !ok || int(stat.Uid) != os.Getuid() || int(stat.Gid) != os.Getgid() {
		t.Fatalf("new dev has wrong numeric owner: %v", info)
	}
	left, err := filepath.Glob(filepath.Join(dev, ".lab-home-init-*"))
	if err != nil || len(left) != 0 {
		t.Fatalf("probe directory was not removed: %v %v", left, err)
	}
}

func TestHomeInitScriptRepairsOnlyEmptyRootLegacyDev(t *testing.T) {
	if os.Geteuid() == 0 {
		t.Skip("non-root probe test")
	}
	run := func(dir string, rootOwner bool) error {
		const image = "lab.local/home-init@sha256:0000000000000000000000000000000000000000000000000000000000000000"
		task := &policy.HomeTask{TaskID: "task-script", CoderUserID: testUser, Namespace: testNS, Attempt: 1}
		_, pod := HomeInitPodObject(image, task, "home-claim", "pvc-uid", testNS, int64(os.Getuid()), int64(os.Getgid()))
		script := pod["spec"].(map[string]any)["containers"].([]any)[0].(map[string]any)["command"].([]any)[2].(string)
		cmd := exec.Command("/bin/sh", "-c", strings.ReplaceAll(script, "/home", dir))
		if rootOwner {
			bin := t.TempDir()
			dev := filepath.Join(dir, "dev")
			wrapper := "#!/bin/sh\nif [ \"$1\" = \"-c\" ] && [ \"$2\" = \"%u\" ] && [ \"$3\" = \"" + dev + "\" ]; then echo 0; else exec /usr/bin/stat \"$@\"; fi\n"
			if err := os.WriteFile(filepath.Join(bin, "stat"), []byte(wrapper), 0o755); err != nil {
				t.Fatal(err)
			}
			cmd.Env = append(os.Environ(), "PATH="+bin+":"+os.Getenv("PATH"))
		}
		out, err := cmd.CombinedOutput()
		if err != nil {
			t.Logf("script output: %s", out)
		}
		return err
	}
	// A user's own empty 0555 dir is intentional: reject, never rename.
	own := t.TempDir()
	if err := os.Mkdir(filepath.Join(own, "dev"), 0o555); err != nil {
		t.Fatal(err)
	}
	if err := run(own, false); err == nil {
		t.Fatal("user-owned unwritable dev was renamed")
	}
	if backups, _ := filepath.Glob(filepath.Join(own, ".dev-before-r26-*")); len(backups) != 0 {
		t.Fatalf("user-owned dev was preserved as a backup unexpectedly: %v", backups)
	}
	// A simulated confirmed root-owned empty legacy dev is preserved and replaced.
	legacy := t.TempDir()
	if err := os.Mkdir(filepath.Join(legacy, "dev"), 0o555); err != nil {
		t.Fatal(err)
	}
	if err := run(legacy, true); err != nil {
		t.Fatalf("root-owned empty legacy dev was not repaired: %v", err)
	}
	backups, _ := filepath.Glob(filepath.Join(legacy, ".dev-before-r26-*"))
	if len(backups) != 1 {
		t.Fatalf("legacy dev was not preserved: %v", backups)
	}
	info, err := os.Stat(filepath.Join(legacy, "dev"))
	if err != nil || info.Mode().Perm() != 0o700 {
		t.Fatalf("repaired dev = %v %v", info, err)
	}
	// Existing writable dev with data is left untouched.
	existing := t.TempDir()
	dev := filepath.Join(existing, "dev")
	if err := os.Mkdir(dev, 0o700); err != nil {
		t.Fatal(err)
	}
	file := filepath.Join(dev, "data.txt")
	if err := os.WriteFile(file, []byte("keep"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := run(existing, false); err != nil {
		t.Fatalf("existing dev rejected: %v", err)
	}
	if data, err := os.ReadFile(file); err != nil || string(data) != "keep" {
		t.Fatalf("existing data changed: %q %v", data, err)
	}
	// Symlink and non-empty non-writable dirs are refused.
	link := t.TempDir()
	if err := os.Symlink(existing, filepath.Join(link, "dev")); err != nil {
		t.Fatal(err)
	}
	if err := run(link, false); err == nil {
		t.Fatal("symlink dev was accepted")
	}
	nonEmpty := t.TempDir()
	nonEmptyDev := filepath.Join(nonEmpty, "dev")
	if err := os.Mkdir(nonEmptyDev, 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(nonEmptyDev, "keep"), []byte("x"), 0o400); err != nil {
		t.Fatal(err)
	}
	if err := os.Chmod(nonEmptyDev, 0o555); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = os.Chmod(nonEmptyDev, 0o755) })
	if err := run(nonEmpty, false); err == nil {
		t.Fatal("non-empty non-writable dev was accepted")
	}
}
