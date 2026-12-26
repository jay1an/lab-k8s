package homebackup

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/kube"
)

const (
	testOwner = "11111111-1111-4111-8111-111111111111"
	testNS    = "coder-u-test"
	testClaim = "home-test"
	testPV    = "pv-home-real"
	testCR    = "vol-cr-short"
	testJob   = "lab-home-11111111111141118111111111111111"
)

type reportRecorder struct {
	mu    sync.Mutex
	items []Observation
	err   error
}

func (r *reportRecorder) ReportScheduledObservation(_ context.Context, o Observation) error {
	r.mu.Lock()
	defer r.mu.Unlock()
	r.items = append(r.items, o)
	return r.err
}
func (r *reportRecorder) count() int { r.mu.Lock(); defer r.mu.Unlock(); return len(r.items) }

func collectorObjects() map[string]any {
	group := GroupName(testOwner, "pvc-test-uid")
	pvc := map[string]any{"metadata": map[string]any{"name": testClaim, "uid": "pvc-test-uid", "labels": map[string]any{"lab.example/owner-id": testOwner}},
		"spec": map[string]any{"volumeName": testPV}, "status": map[string]any{"phase": "Bound"}}
	pv := map[string]any{"metadata": map[string]any{"name": testPV}, "spec": map[string]any{
		"claimRef": map[string]any{"name": testClaim, "uid": "pvc-test-uid"},
		"csi":      map[string]any{"driver": "driver.longhorn.io", "volumeHandle": testCR}}}
	volume := map[string]any{"metadata": map[string]any{"name": testCR, "uid": "vol-uid", "labels": map[string]any{
		"recurring-job-group.longhorn.io/" + group: "enabled", "lab.example/owner-id": testOwner}},
		"status": map[string]any{"kubernetesStatus": map[string]any{"namespace": testNS, "pvcName": testClaim, "pvName": testPV}}}
	job := map[string]any{"metadata": map[string]any{"name": testJob, "labels": map[string]any{"lab.example/owner-id": testOwner}},
		"spec": map[string]any{"groups": []any{group}, "labels": map[string]any{"lab.example/owner-id": testOwner}}}
	backup := map[string]any{"metadata": map[string]any{"name": "backup-a", "uid": "backup-a-uid", "labels": map[string]any{"lab.example/owner-id": testOwner}},
		"spec":   map[string]any{"labels": map[string]any{"RecurringJob": testJob}},
		"status": map[string]any{"volumeName": testCR, "state": "Completed", "backupCreatedAt": "2026-12-14T00:00:00Z", "progress": 100}}
	manual := map[string]any{"metadata": map[string]any{"name": "manual", "uid": "manual-uid"},
		"spec":   map[string]any{"labels": map[string]any{}},
		"status": map[string]any{"volumeName": testCR, "state": "Error", "error": "secret raw error"}}
	return map[string]any{
		"/api/v1/namespaces/" + testNS + "/persistentvolumeclaims/" + testClaim:         pvc,
		"/api/v1/persistentvolumes/" + testPV:                                           pv,
		"/apis/longhorn.io/v1beta2/namespaces/longhorn-system/volumes/" + testCR:        volume,
		"/apis/longhorn.io/v1beta2/namespaces/longhorn-system/recurringjobs/" + testJob: job,
		"/apis/longhorn.io/v1beta2/namespaces/longhorn-system/backups":                  []any{backup, manual},
	}
}

func newFakeKube(t *testing.T, objects map[string]any, listStatus int) (*kube.Client, *int) {
	t.Helper()
	calls := 0
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		calls++
		if r.Method != http.MethodGet {
			t.Error("unexpected write to read-only backup fixture")
			w.WriteHeader(http.StatusMethodNotAllowed)
			return
		}
		if strings.HasSuffix(r.URL.Path, "/backups") {
			if listStatus != 0 {
				w.WriteHeader(listStatus)
				return
			}
			items, ok := objects[r.URL.Path]
			if !ok {
				http.NotFound(w, r)
				return
			}
			_ = json.NewEncoder(w).Encode(map[string]any{"items": items})
			return
		}
		obj, ok := objects[r.URL.Path]
		if !ok {
			http.NotFound(w, r)
			return
		}
		_ = json.NewEncoder(w).Encode(obj)
	}))
	t.Cleanup(srv.Close)
	c, err := kube.New(srv.URL, "", nil)
	if err != nil {
		t.Fatal(err)
	}
	return c, &calls
}

func TestCollectorSendsOneTrustedObservation(t *testing.T) {
	kubeClient, _ := newFakeKube(t, collectorObjects(), 0)
	rec := &reportRecorder{}
	c := &Collector{Reader: kubeClient, Reporter: rec, LonghornNamespace: "longhorn-system"}
	obs, err := c.Scan(context.Background(), ScanTarget{OwnerID: testOwner, Namespace: testNS, Claim: testClaim,
		ObservedAt: time.Date(2026, 12, 14, 2, 0, 0, 0, time.UTC)})
	if err != nil {
		t.Fatal(err)
	}
	if rec.count() != 1 {
		t.Fatalf("reports=%d", rec.count())
	}
	if obs.Volume != testPV || obs.PVCUID != "pvc-test-uid" || obs.RunID != "scheduled:"+testJob+":backup-a-uid" || obs.State != StateSuccess {
		t.Fatalf("observation: %+v", obs)
	}
	if strings.Contains(fmt.Sprint(obs), "secret raw error") {
		t.Fatal("raw error leaked")
	}
	if obs.ObservedAt != "2026-12-14T02:00:00.000000Z" {
		t.Fatalf("observed: %s", obs.ObservedAt)
	}
}

func TestCollectorNoReportOnBindingOrReadFailure(t *testing.T) {
	objects := collectorObjects()
	delete(objects, "/apis/longhorn.io/v1beta2/namespaces/longhorn-system/recurringjobs/"+testJob)
	kubeClient, _ := newFakeKube(t, objects, 0)
	rec := &reportRecorder{}
	c := &Collector{Reader: kubeClient, Reporter: rec, LonghornNamespace: "longhorn-system"}
	if _, err := c.Scan(context.Background(), ScanTarget{OwnerID: testOwner, Namespace: testNS, Claim: testClaim, ObservedAt: time.Now()}); err == nil {
		t.Fatal("missing job accepted")
	}
	if rec.count() != 0 {
		t.Fatalf("reported on failure: %d", rec.count())
	}
	// A successful empty list is a trusted scan and is allowed to produce unknown.
	objects = collectorObjects()
	objects["/apis/longhorn.io/v1beta2/namespaces/longhorn-system/backups"] = []any{}
	kubeClient, _ = newFakeKube(t, objects, 0)
	rec = &reportRecorder{}
	c = &Collector{Reader: kubeClient, Reporter: rec, LonghornNamespace: "longhorn-system"}
	obs, err := c.Scan(context.Background(), ScanTarget{OwnerID: testOwner, Namespace: testNS, Claim: testClaim, ObservedAt: time.Now()})
	if err != nil || rec.count() != 1 || obs.State != StateUnknown || obs.RunID != "" {
		t.Fatalf("empty list: %+v err=%v reports=%d", obs, err, rec.count())
	}
}

func TestCollectorRetrySameObservationAndServiceFailures(t *testing.T) {
	kubeClient, _ := newFakeKube(t, collectorObjects(), 0)
	rec := &reportRecorder{}
	c := &Collector{Reader: kubeClient, Reporter: rec, LonghornNamespace: "longhorn-system"}
	at := time.Date(2026, 12, 14, 2, 0, 0, 123456000, time.UTC)
	a, err := c.Scan(context.Background(), ScanTarget{OwnerID: testOwner, Namespace: testNS, Claim: testClaim, ObservedAt: at})
	if err != nil {
		t.Fatal(err)
	}
	b, err := c.Scan(context.Background(), ScanTarget{OwnerID: testOwner, Namespace: testNS, Claim: testClaim, ObservedAt: at})
	if err != nil {
		t.Fatal(err)
	}
	if a.ObservedAt != b.ObservedAt || a.RunID != b.RunID || rec.count() != 2 {
		t.Fatalf("retry changed snapshot: %+v %+v", a, b)
	}
	for _, status := range []int{409, 503} {
		client, _ := newFakeKube(t, collectorObjects(), 0)
		failing := &reportRecorder{err: fmt.Errorf("scheduled observation returned HTTP %d", status)}
		c := &Collector{Reader: client, Reporter: failing, LonghornNamespace: "longhorn-system"}
		if _, err := c.Scan(context.Background(), ScanTarget{OwnerID: testOwner, Namespace: testNS, Claim: testClaim, ObservedAt: at}); err == nil {
			t.Fatalf("HTTP %d swallowed", status)
		}
	}
}

func TestHTTPReporterUsesStorageBearerAndLoopback(t *testing.T) {
	var seenAuth, seenPath string
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		seenAuth, seenPath = r.Header.Get("Authorization"), r.URL.Path
		body, _ := io.ReadAll(r.Body)
		if !strings.Contains(string(body), `"state":"unknown"`) {
			t.Errorf("body=%s", body)
		}
		w.WriteHeader(http.StatusOK)
	}))
	defer srv.Close()
	r := HTTPReporter{BaseURL: srv.URL, Token: "storage-token"}
	if err := r.ReportScheduledObservation(context.Background(), Observation{State: StateUnknown, OwnerID: testOwner}); err != nil {
		t.Fatal(err)
	}
	if seenAuth != "Bearer storage-token" || seenPath != "/internal/v1/storage/home/backups/observations" {
		t.Fatalf("auth=%q path=%q", seenAuth, seenPath)
	}
	if err := (HTTPReporter{BaseURL: srv.URL}).ReportScheduledObservation(context.Background(), Observation{State: StateUnknown}); err == nil {
		t.Fatal("missing storage token accepted")
	}
}

func TestCollectorRejectsAmbiguousShortAndPartialContradiction(t *testing.T) {
	const volumes = "/apis/longhorn.io/v1beta2/namespaces/longhorn-system/volumes"
	// Ambiguous shortened names: both claim the same binding.
	objects := collectorObjects()
	pv := objects["/api/v1/persistentvolumes/"+testPV].(map[string]any)
	nestedStringMap(pv, "spec", "csi")["volumeHandle"] = testCR + "-long"
	objects["/apis/longhorn.io/v1beta2/namespaces/longhorn-system/volumes/"+testCR+"-long"] = nil
	delete(objects, "/apis/longhorn.io/v1beta2/namespaces/longhorn-system/volumes/"+testCR)
	v1 := collectorObjects()["/apis/longhorn.io/v1beta2/namespaces/longhorn-system/volumes/"+testCR].(map[string]any)
	v2 := collectorObjects()["/apis/longhorn.io/v1beta2/namespaces/longhorn-system/volumes/"+testCR].(map[string]any)
	nestedStringMap(v2, "metadata")["name"] = testCR + "-l"
	nestedStringMap(v2, "metadata")["uid"] = "second"
	objects[volumes] = []any{v1, v2}
	client, _ := newFakeKube(t, objects, 0)
	rec := &reportRecorder{}
	c := &Collector{Reader: client, Reporter: rec, LonghornNamespace: "longhorn-system"}
	if _, err := c.Scan(context.Background(), ScanTarget{OwnerID: testOwner, Namespace: testNS, Claim: testClaim, ObservedAt: time.Now()}); err == nil || rec.count() != 0 {
		t.Fatalf("ambiguous accepted: err=%v reports=%d", err, rec.count())
	}
	// Partial status contradiction: namespace missing but pvName points elsewhere.
	objects = collectorObjects()
	vol := objects["/apis/longhorn.io/v1beta2/namespaces/longhorn-system/volumes/"+testCR].(map[string]any)
	binding := nestedStringMap(vol, "status", "kubernetesStatus")
	delete(binding, "namespace")
	binding["pvName"] = "another-pv"
	client, _ = newFakeKube(t, objects, 0)
	rec = &reportRecorder{}
	c = &Collector{Reader: client, Reporter: rec, LonghornNamespace: "longhorn-system"}
	if _, err := c.Scan(context.Background(), ScanTarget{OwnerID: testOwner, Namespace: testNS, Claim: testClaim, ObservedAt: time.Now()}); err == nil || rec.count() != 0 {
		t.Fatalf("partial contradiction accepted: err=%v reports=%d", err, rec.count())
	}
}

func TestCollectorNullItemsIsNotAnEmptyList(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/apis/longhorn.io/v1beta2/namespaces/longhorn-system/backups" {
			_, _ = w.Write([]byte(`{"items":null}`))
			return
		}
		objects := collectorObjects()
		if obj, ok := objects[r.URL.Path]; ok {
			_ = json.NewEncoder(w).Encode(obj)
			return
		}
		http.NotFound(w, r)
	}))
	defer srv.Close()
	client, err := kube.New(srv.URL, "", nil)
	if err != nil {
		t.Fatal(err)
	}
	rec := &reportRecorder{}
	c := &Collector{Reader: client, Reporter: rec, LonghornNamespace: "longhorn-system"}
	if _, err := c.Scan(context.Background(), ScanTarget{OwnerID: testOwner, Namespace: testNS, Claim: testClaim, ObservedAt: time.Now()}); err == nil || rec.count() != 0 {
		t.Fatalf("null items treated as empty: err=%v reports=%d", err, rec.count())
	}
}
