package controller

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"path"
	"strings"
	"sync"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

// Count namespace snapshots separately from resource version lists, personal
// schedules, live Pod observation and Policy reports.
type projectionAPI struct {
	mu                                                  sync.Mutex
	afterNamespaceList                                  func()
	t                                                   *testing.T
	objects                                             map[string]map[string]any
	writes, lists, backups, scheduleLists, observations int
	namespaceLists, namespaceGets                       int
	unavailable, reject                                 string
	forceToken                                          bool
}

func (a *projectionAPI) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	a.mu.Lock()
	defer a.mu.Unlock()
	w.Header().Set("Content-Type", "application/json")
	uri := r.URL.Path
	enc := json.NewEncoder(w)
	switch {
	case r.Method == "PATCH":
		if strings.Contains(uri, "/"+a.reject+"/") && a.reject != "" {
			w.WriteHeader(http.StatusForbidden)
			return
		}
		obj := map[string]any{}
		if json.NewDecoder(r.Body).Decode(&obj) != nil {
			w.WriteHeader(400)
			return
		}
		if strings.Contains(uri, "/serviceaccounts/") {
			if obj["automountServiceAccountToken"] != false || len(obj) != 1 {
				a.t.Error("unexpected token policy")
			}
			obj["metadata"] = map[string]any{"name": "default", "namespace": path.Base(path.Dir(path.Dir(uri)))}
			if a.forceToken {
				obj["automountServiceAccountToken"] = true
			}
		}
		a.writes++
		m := nestedMap(obj, "metadata")
		m["uid"] = "uid-" + uri
		m["resourceVersion"] = fmt.Sprintf("written-%d", a.writes)
		a.objects[uri] = obj
		_ = enc.Encode(obj)
	case r.Method != "GET":
		w.WriteHeader(405)
	case uri == "/api/v1/namespaces":
		a.namespaceLists++
		if r.URL.Query().Get("labelSelector") != project.ManagedByLabel+"="+project.ManagedByValue || r.URL.Query().Has("resourceVersion") {
			a.t.Error("expected a current, managed namespace inventory")
		}
		if a.unavailable == "namespaces" {
			w.WriteHeader(403)
			return
		}
		items := []any{}
		for p, obj := range a.objects {
			if path.Dir(p) == uri {
				items = append(items, obj)
			}
		}
		_ = enc.Encode(map[string]any{"items": items, "metadata": map[string]any{"resourceVersion": "current"}})
		if a.afterNamespaceList != nil {
			a.afterNamespaceList()
			a.afterNamespaceList = nil
		}
	case uri == "/apis/longhorn.io/v1beta2/namespaces/longhorn-system/recurringjobs":
		if r.URL.RawQuery != "" || !strings.Contains(r.Header.Get("Accept"), "PartialObjectMetadataList") {
			a.t.Error("expected identities of all jobs within one namespace")
		}
		a.scheduleLists++
		_ = enc.Encode(map[string]any{"kind": "PartialObjectMetadataList", "apiVersion": "meta.k8s.io/v1",
			"metadata": map[string]any{"resourceVersion": "now"}, "items": []any{}})
	case strings.Contains(r.Header.Get("Accept"), "PartialObjectMetadataList"):
		a.lists++
		kind := path.Base(uri)
		if kind == a.unavailable {
			w.WriteHeader(406)
			return
		}
		query := r.URL.Query()
		if kind == "serviceaccounts" {
			if query.Get("fieldSelector") != "metadata.name=default" {
				a.t.Error("missing account selector")
			}
		} else if query.Get("labelSelector") != project.ManagedByLabel+"="+project.ManagedByValue {
			a.t.Error("missing owner selector")
		}
		items := []any{}
		for p, obj := range a.objects {
			if path.Base(path.Dir(p)) != kind {
				continue
			}
			items = append(items, map[string]any{"apiVersion": "meta.k8s.io/v1", "kind": "PartialObjectMetadata", "metadata": obj["metadata"]})
		}
		_ = enc.Encode(map[string]any{"kind": "PartialObjectMetadataList", "apiVersion": "meta.k8s.io/v1",
			"metadata": map[string]any{"resourceVersion": "now"}, "items": items})
	case strings.Contains(uri, "/recurringjobs/"):
		a.backups++
		http.NotFound(w, r)
	case strings.HasPrefix(uri, "/api/v1/namespaces/"):
		if path.Dir(uri) == "/api/v1/namespaces" {
			a.namespaceGets++
		}
		if a.objects[uri] == nil {
			http.NotFound(w, r)
			return
		}
		_ = enc.Encode(a.objects[uri])
	default:
		if uri == "/api/v1/pods" {
			a.observations++
		}
		_, _ = w.Write([]byte(`{"items":[]}`))
	}
}

func projectionFixture(t *testing.T) (*Controller, *projectionAPI, *fakePolicy) {
	t.Helper()
	data := studentState()
	second := data.Users[0]
	second.Username = "bob"
	second.UserID = "55555555-5555-4555-8555-555555555555"
	second.Namespace = "coder-u-" + second.UserID
	second.OwnerLabel = second.UserID
	second.Home.Namespace = second.Namespace
	second.Home.Claim = policy.HomeClaimFor(second.UserID)
	uid := int64(200002)
	second.Home.UID, second.Home.GID = &uid, &uid
	data.Users = append(data.Users, second)
	api := &projectionAPI{t: t, objects: map[string]map[string]any{}}
	server := httptest.NewServer(api)
	t.Cleanup(server.Close)
	client, err := kube.New(server.URL, "", nil)
	if err != nil {
		t.Fatal(err)
	}
	lab := &fakePolicy{state: data}
	policyServer := lab.server(t)
	t.Cleanup(policyServer.Close)
	return &Controller{
		Client: client, Policy: policy.New(policyServer.URL, "test"), Store: &MemoryStore{}, ManagedStudents: true,
	}, api, lab
}

func reconcileStudents(t *testing.T, ctrl *Controller) Stats {
	t.Helper()
	rows, err := ctrl.Reconcile(context.Background())
	if err != nil || len(rows) != 2 {
		t.Fatalf("projection: %v %+v", err, rows)
	}
	for _, row := range rows {
		if !row.Ready || row.Applied == 0 {
			t.Fatalf("lost namespace heartbeat: %+v", row)
		}
	}
	return ctrl.Stats()
}

func TestUnchangedProjectionStillChecksEveryUser(t *testing.T) {
	c, api, lab := projectionFixture(t)
	now := time.Now()
	c.Now = func() time.Time { return now }
	first := reconcileStudents(t, c)
	lab.mu.Lock()
	for i := range lab.state.Users {
		lab.state.Users[i].NamespaceReady = true
	}
	lab.mu.Unlock()
	now = now.Add(2 * time.Second)
	if first.ProjectionWrites < 16 || first.ProjectionUnchanged != 0 {
		t.Fatal("did not apply full initial state", first)
	}
	second := reconcileStudents(t, c)
	if second.ProjectionWrites != first.ProjectionWrites || second.ProjectionUnchanged != first.ProjectionWrites ||
		second.Applied != first.Applied*2 {
		t.Fatalf("unchanged projection repeated writes or lost status: %+v %+v", first, second)
	}
	api.mu.Lock()
	if api.namespaceLists != 1 || api.namespaceGets != 2 {
		t.Errorf("wanted two initial namespace GETs and one subsequent list, got %d GETs and %d lists", api.namespaceGets, api.namespaceLists)
	}
	if api.lists != 6 || api.observations != 2 || api.scheduleLists != 2 || api.backups != 0 || int64(api.writes) != first.ProjectionWrites {
		t.Errorf("lists=%d observations=%d backup lists=%d gets=%d writes=%d", api.lists, api.observations, api.scheduleLists, api.backups, api.writes)
	}
	api.mu.Unlock()
	lab.mu.Lock()
	if len(lab.statusReports) != 2 {
		t.Error("repeated an acknowledged, healthy status before the heartbeat")
	}
	lab.mu.Unlock()
	now = now.Add(28 * time.Second)
	reconcileStudents(t, c)
	lab.mu.Lock()
	defer lab.mu.Unlock()
	if len(lab.statusReports) != 4 {
		t.Error("missing periodic namespace heartbeats")
	}
}

func TestProjectionRepairsDriftWithoutPolicyChange(t *testing.T) {
	c, api, _ := projectionFixture(t)
	first := reconcileStudents(t, c)
	api.mu.Lock()
	for uri, obj := range api.objects {
		if !strings.Contains(uri, testNS) {
			continue
		}
		meta := nestedMap(obj, "metadata")
		switch path.Base(path.Dir(uri)) {
		case "serviceaccounts":
			obj["automountServiceAccountToken"] = true
			meta["resourceVersion"] = "drift"
		case "resourcequotas":
			meta["uid"] = "same-name-replacement"
		case "limitranges":
			delete(api.objects, uri)
		case "namespaces":
			meta["resourceVersion"] = "changed"
		}
	}
	api.mu.Unlock()
	after := reconcileStudents(t, c)
	if after.ProjectionWrites != first.ProjectionWrites+4 {
		t.Fatal("incorrect drift repair count", after)
	}
	steady := reconcileStudents(t, c)
	if steady.ProjectionWrites != after.ProjectionWrites {
		t.Fatal("repaired versions not learned")
	}
	c.WorkspaceWeb = true
	changed := reconcileStudents(t, c)
	if changed.ProjectionWrites != steady.ProjectionWrites+2 {
		t.Fatal("missed policy-only change", changed)
	}
	api.mu.Lock()
	defer api.mu.Unlock()
	if api.objects["/api/v1/namespaces/"+testNS+"/serviceaccounts/default"]["automountServiceAccountToken"] != false {
		t.Error("token still mounted")
	}
}

func TestMissingProjectionVersionsReapplyAndRecover(t *testing.T) {
	c, api, _ := projectionFixture(t)
	first := reconcileStudents(t, c)
	api.mu.Lock()
	api.unavailable = "networkpolicies"
	api.mu.Unlock()
	after := reconcileStudents(t, c)
	if after.VersionListFailures != 1 || after.ProjectionWrites <= first.ProjectionWrites+3 || after.ProjectionUnchanged == 0 {
		t.Fatal("did not isolate unavailable list to one resource", after)
	}
	api.mu.Lock()
	api.unavailable = ""
	api.mu.Unlock()
	steady := reconcileStudents(t, c)
	if steady.ProjectionWrites != after.ProjectionWrites || steady.VersionListFailures != 1 {
		t.Fatal("failed to recover", steady)
	}
}

func TestRejectedProjectionCannotBeReused(t *testing.T) {
	for _, kind := range []string{"rolebindings", "serviceaccounts"} {
		t.Run(kind, func(t *testing.T) {
			c, api, _ := projectionFixture(t)
			api.reject = kind
			if kind == "serviceaccounts" {
				api.reject = ""
				api.forceToken = true
			}
			if _, err := c.Reconcile(context.Background()); err == nil || len(c.projections) != 0 {
				t.Fatal("learned an incomplete projection")
			}
			api.mu.Lock()
			api.reject = ""
			api.forceToken = false
			api.mu.Unlock()
			reapply := reconcileStudents(t, c)
			if reapply.ProjectionUnchanged != 0 {
				t.Fatal("partially applied user skipped recovery")
			}
		})
	}
}

func TestSuspensionAndScopeChangesTakeEffectOnNextPass(t *testing.T) {
	c, api, lab := projectionFixture(t)
	c.WorkspaceWeb = true
	initial := reconcileStudents(t, c)
	steady := reconcileStudents(t, c)
	lab.mu.Lock()
	lab.state.Users[0].Status = "suspended"
	lab.state.Users[0].Revision++
	lab.state.Revision++
	lab.mu.Unlock()
	changed := reconcileStudents(t, c)
	if changed.ProjectionWrites <= steady.ProjectionWrites || changed.ProjectionWrites-steady.ProjectionWrites > initial.ProjectionWrites/2 {
		t.Fatal("unexpected number of suspension writes", changed)
	}
	api.mu.Lock()
	for uri, obj := range api.objects {
		if !strings.HasSuffix(uri, "/lab-runtime-public-web") {
			continue
		}
		rules, _ := nestedMap(obj, "spec")["egress"].([]any)
		if (len(rules) == 0) != strings.Contains(uri, testNS) {
			t.Error("unexpected account affected by web revocation")
		}
	}
	ns := api.objects["/api/v1/namespaces/"+testNS]
	if nestedMap(nestedMap(ns, "metadata"), "labels")[project.SuspendedLabel] != "true" {
		t.Error("suspension missing")
	}
	api.mu.Unlock()

	c.ManagedStudents = false
	c.PilotOwners = []string{testUser}
	statuses, err := c.Reconcile(context.Background())
	if err != nil || len(statuses) != 1 || !statuses[0].Suspended || !statuses[0].Ready {
		t.Fatalf("scope: %v %+v", err, statuses)
	}
	if len(c.projections) != int(initial.ProjectionWrites)/2 {
		t.Fatal("proofs retained for removed owner")
	}
	before := c.Stats()
	c.ManagedStudents = true
	again := reconcileStudents(t, c)
	if again.ProjectionWrites-before.ProjectionWrites != initial.ProjectionWrites/2 {
		t.Fatal("re-enrollment reused stale proofs")
	}
}
