package homebackup

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
)

type locationSource struct {
	data   map[string][]map[string]any
	calls  map[string]int
	broken string
}

func (r *locationSource) ListObjects(_ context.Context, resource kube.Resource, ns, selector string) ([]map[string]any, error) {
	wantNS, wantSelector := "", ""
	switch resource.Plural {
	case "persistentvolumeclaims":
		wantSelector = "lab.example/managed-by=lab-runtime"
	case "persistentvolumes":
	case "volumes", "replicas":
		wantNS = "longhorn-system"
	default:
		return nil, errors.New("unexpected resource")
	}
	if ns != wantNS || selector != wantSelector {
		return nil, errors.New("wrong scope")
	}
	r.calls[resource.Plural]++
	if r.broken == resource.Plural {
		return nil, errors.New("private cluster error")
	}
	return r.data[resource.Plural], nil
}

type locationSink struct {
	rows   []Location
	reject string
}

func (m *locationSink) ReportLocation(ctx context.Context, row Location) error {
	if ctx.Err() != nil {
		return ctx.Err()
	}
	if until, ok := ctx.Deadline(); !ok || time.Until(until) > 3*time.Second {
		return errors.New("report was not bounded")
	}
	if row.OwnerID == m.reject {
		return errors.New("private response")
	}
	m.rows = append(m.rows, row)
	return nil
}

func locationFixtures(n int) ([]policy.User, *locationSource) {
	source := &locationSource{data: map[string][]map[string]any{}, calls: map[string]int{}}
	var users []policy.User
	for i := 1; i <= n; i++ {
		owner := fmt.Sprintf("11111111-1111-4111-8111-%012d", i)
		pvcID, pv, handle, volumeID := "uid-"+owner, "pv-"+owner, "handle-"+owner, "vol-"+owner
		ns, claim := policy.NamespaceFor(owner), policy.HomeClaimFor(owner)
		uid, quota := int64(200000+i), int64(10)<<30
		users = append(users, policy.User{UserID: owner, Namespace: ns, ManagedStudent: true, Quota: policy.QuotaProjection{HomeStorageBytes: quota},
			Home: policy.HomeProjection{Ready: true, Initialized: true, BackendKind: "longhorn", Namespace: ns, Claim: claim, StorageClass: homeClass,
				Volume: pv, CSIDriver: "driver.longhorn.io", UID: &uid, GID: &uid, RequestedBytes: &quota}})
		add := func(resource string, meta, spec, status map[string]any) {
			source.data[resource] = append(source.data[resource], map[string]any{"metadata": meta, "spec": spec, "status": status})
		}
		add("persistentvolumeclaims",
			map[string]any{"name": claim, "namespace": ns, "uid": pvcID, "labels": map[string]any{"lab.example/owner-id": owner, "lab.example/managed-by": "lab-runtime"}},
			map[string]any{"storageClassName": homeClass, "volumeName": pv}, map[string]any{"phase": "Bound"})
		add("persistentvolumes", map[string]any{"name": pv, "uid": "pvuid-" + owner},
			map[string]any{"storageClassName": homeClass, "claimRef": map[string]any{"name": claim, "uid": pvcID, "namespace": ns},
				"csi": map[string]any{"driver": "driver.longhorn.io", "volumeHandle": handle}}, map[string]any{"phase": "Bound"})
		add("volumes", map[string]any{"name": handle, "uid": volumeID, "namespace": "longhorn-system"},
			map[string]any{"numberOfReplicas": float64(1)}, map[string]any{"state": "detached", "robustness": "unknown", "currentNodeID": "not-a-replica",
				"kubernetesStatus": map[string]any{"namespace": ns, "pvcName": claim, "pvName": pv}})
		add("replicas", map[string]any{"name": "rep-" + owner, "uid": "repuid-" + owner, "namespace": "longhorn-system",
			"labels":          map[string]any{"longhornvolume": handle, "longhorndiskuuid": "disk", "longhornnode": "lab-t4-01"},
			"ownerReferences": []any{map[string]any{"apiVersion": "longhorn.io/v1beta2", "kind": "Volume", "name": handle, "uid": volumeID}}},
			map[string]any{"volumeName": handle, "diskID": "disk", "diskPath": "/data/longhorn", "nodeID": "lab-t4-01", "active": true,
				"evictionRequested": false, "healthyAt": "2026-12-01T00:00:00Z", "failedAt": ""}, map[string]any{"currentState": "stopped"})
	}
	return users, source
}

func TestLocationsBatchAndRetry(t *testing.T) {
	users, reader := locationFixtures(128)
	vs := nestedStringMap(reader.data["volumes"][1], "status")
	vs["state"], vs["robustness"] = "attached", "healthy"
	nestedStringMap(reader.data["replicas"][1], "status")["currentState"] = "running"
	sink := &locationSink{reject: users[0].UserID}
	scanner := &LocationCollector{Reader: reader, Reporter: sink}
	t1 := time.Now().UTC()
	err := scanner.collect(context.Background(), users, t1)
	if err == nil || strings.Contains(err.Error(), "private") || len(sink.rows) != 127 {
		t.Fatal("recipient error was leaked or interrupted other reports")
	}
	for i, observed := range sink.rows {
		if observed.ObservedAt != t1 || observed.Volume != users[i+1].Home.Volume || observed.Kind != "longhorn" ||
			observed.Placement.Kind != "longhorn" || len(observed.Placement.Nodes) != 1 ||
			observed.Placement.Nodes[0] != (ReplicaNode{"lab-t4-01", "/data/longhorn"}) {
			t.Fatal("mismatched location")
		}
	}
	sink.reject = ""
	sink.rows = nil
	if err = scanner.collect(context.Background(), users, t1.Add(time.Minute)); err != nil || len(sink.rows) != 128 {
		t.Fatal("retry did not recover")
	}
	if len(reader.calls) != 4 {
		t.Fatal(reader.calls)
	}
	for _, calls := range reader.calls {
		if calls != 2 {
			t.Fatal("expected exactly one of each list per refresh")
		}
	}
}

func TestLocationRequiresCurrentHealthyReplica(t *testing.T) {
	for _, problem := range []string{"rebound", "mismatched-pv", "owner", "handle", "retired", "wrong-disk", "no-disk", "node-label", "volume-label", "parent-uid", "parent-name",
		"missing-replica", "evicting", "inactive", "failed", "wrong-state", "rebuild", "incomplete", "uninitialized", "missing-uid", "no-healthy-time", "cross-owner", "wrong-ns", "wrong-backend",
		"faulted", "migrating", "restoring"} {
		t.Run(problem, func(t *testing.T) {
			users, r := locationFixtures(2)
			first := users[0]
			vol, rep := r.data["volumes"][0], r.data["replicas"][0]
			labels := nestedStringMap(rep, "metadata", "labels")
			parent := nestedValue(rep, "metadata", "ownerReferences").([]any)[0].(map[string]any)
			spec := nestedStringMap(rep, "spec")
			switch problem {
			case "rebound":
				nestedStringMap(r.data["persistentvolumes"][0], "spec", "claimRef")["uid"] = "replacement"
			case "mismatched-pv":
				users[0].Home.Volume = users[1].Home.Volume
			case "owner":
				nestedStringMap(r.data["persistentvolumeclaims"][0], "metadata", "labels")["lab.example/owner-id"] = users[1].UserID
			case "handle":
				nestedStringMap(r.data["persistentvolumes"][0], "spec", "csi")["volumeHandle"] = first.Home.Volume
			case "retired":
				nestedStringMap(rep, "metadata")["deletionTimestamp"] = "today"
			case "wrong-disk":
				spec["diskPath"] = "/"
			case "no-disk":
				spec["diskID"] = ""
			case "node-label":
				labels["longhornnode"] = "another"
			case "volume-label":
				labels["longhornvolume"] = "unexpected"
			case "parent-uid":
				parent["uid"] = "old-volume"
			case "parent-name":
				parent["name"] = first.Home.Volume
			case "missing-replica":
				r.data["replicas"] = r.data["replicas"][1:]
			case "evicting":
				spec["evictionRequested"] = true
			case "inactive":
				spec["active"] = false
			case "failed":
				spec["failedAt"] = "2026-12-29T00:00:00Z"
			case "faulted":
				nestedStringMap(vol, "status")["robustness"] = "faulted"
			case "migrating":
				nestedStringMap(vol, "spec")["migrationNodeID"] = "lab-t4-02"
			case "restoring":
				nestedStringMap(vol, "status")["restoreRequired"] = true
			case "wrong-state":
				nestedStringMap(rep, "status")["currentState"] = "running"
			case "rebuild":
				nestedStringMap(vol, "status")["state"] = "attaching"
			case "incomplete":
				nestedStringMap(vol, "spec")["numberOfReplicas"] = float64(2)
			case "uninitialized":
				users[0].Home.Initialized = false
			case "missing-uid":
				parent["uid"] = nil
			case "no-healthy-time":
				spec["healthyAt"] = ""
			case "cross-owner":
				nestedStringMap(vol, "metadata")["labels"] = map[string]any{"lab.example/owner-id": users[1].UserID}
			case "wrong-ns":
				nestedStringMap(vol, "status", "kubernetesStatus")["namespace"] = users[1].Namespace
			case "wrong-backend":
				users[0].Home.BackendKind = "nfs"
			}
			sink := &locationSink{}
			collector := LocationCollector{Reader: r, Reporter: sink}
			if err := collector.collect(context.Background(), users, time.Now()); err == nil || len(sink.rows) != 1 || sink.rows[0].OwnerID != users[1].UserID {
				t.Fatal("one bad binding should suppress that Home only")
			}
		})
	}
}

func TestLocationInventoriesFailClosed(t *testing.T) {
	for _, issue := range []string{"persistentvolumeclaims", "persistentvolumes", "replicas", "volumes", "duplicate", "empty-uid", "foreign-namespace"} {
		t.Run(issue, func(t *testing.T) {
			u, r := locationFixtures(1)
			switch issue {
			case "duplicate":
				r.data["replicas"] = append(r.data["replicas"], r.data["replicas"][0])
			case "empty-uid":
				delete(nestedStringMap(r.data["replicas"][0], "metadata"), "uid")
			case "foreign-namespace":
				nestedStringMap(r.data["replicas"][0], "metadata")["namespace"] = "other"
			default:
				r.broken = issue
			}
			sink := &locationSink{}
			c := LocationCollector{Reader: r, Reporter: sink}
			if err := c.collect(context.Background(), u, time.Now()); err == nil || len(sink.rows) > 0 || strings.Contains(err.Error(), "private") {
				t.Fatal("incomplete inventory was published or exposed")
			}
		})
	}
}

func TestLocationUsesCurrentEnrollmentScope(t *testing.T) {
	users, r := locationFixtures(5)
	users[0].ManagedStudent = false
	users[1].ManagedStudent = false // not in the explicit list
	users[2].Home.Ready = false
	users[3].Home.BackendKind = "nfs"
	source := &fakeSource{state: stateWith(append(users, users[0])...)}
	sink := &locationSink{}
	l := Loop{Source: source, Locations: &LocationCollector{Reader: r, Reporter: sink}, ObserveDaily: true, ManagedStudents: true}
	scope := map[string]bool{users[0].UserID: true, users[3].UserID: true}
	if err := l.refreshLocations(context.Background(), scope, time.Now); err != nil {
		t.Fatal(err)
	}
	if len(sink.rows) != 2 || sink.rows[0].OwnerID != users[0].UserID || sink.rows[1].OwnerID != users[4].UserID {
		t.Fatal("invalid enrollment scope")
	}
	l.ManagedStudents = false
	sink.rows = nil
	if err := l.refreshLocations(context.Background(), scope, time.Now); err != nil || len(sink.rows) != 1 {
		t.Fatal("scope expanded")
	}
}

func TestReportLocationRequiresExactReceiptAndNoRedirect(t *testing.T) {
	var hits atomic.Int32
	users, r := locationFixtures(1)
	sink := &locationSink{}
	c := LocationCollector{Reader: r, Reporter: sink}
	if err := c.collect(context.Background(), users, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	loc := sink.rows[0]
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost || r.URL.Path != "/internal/v1/storage/home/observations" || r.Header.Get("Authorization") != "Bearer test-storage" {
			t.Error("unexpected route or identity")
			w.WriteHeader(400)
			return
		}
		var doc map[string]any
		if json.NewDecoder(r.Body).Decode(&doc) != nil || len(doc) != 5 || doc["usage"] != nil || doc["owner_id"] != loc.OwnerID || doc["volume_name"] != loc.Volume || doc["observed_at"] == nil || doc["backend_kind"] != "longhorn" || doc["location"] == nil {
			t.Error("unexpected payload")
		}
		switch hits.Add(1) {
		case 1:
			http.Redirect(w, r, "/wrong", http.StatusTemporaryRedirect)
		case 2:
			http.Error(w, "private report", http.StatusForbidden)
		case 3:
			fmt.Fprint(w, `{"accepted":true}`)
		case 4:
			fmt.Fprint(w, strings.Repeat(" ", 16<<10)+`{}`)
		default:
			json.NewEncoder(w).Encode(map[string]any{"accepted": true, "owner_id": loc.OwnerID, "volume_name": loc.Volume, "backend_kind": "longhorn"})
		}
	}))
	defer server.Close()
	rep := HTTPReporter{BaseURL: server.URL}
	if rep.ReportLocation(context.Background(), loc) == nil || hits.Load() != 0 {
		t.Fatal("missing token sent")
	}
	rep.Token = "test-storage"
	for i := 0; i < 4; i++ {
		if err := rep.ReportLocation(context.Background(), loc); err == nil || strings.Contains(err.Error(), "private") {
			t.Fatal("negative case accepted or exposed", i)
		}
	}
	if err := rep.ReportLocation(context.Background(), loc); err != nil || hits.Load() != 5 {
		t.Fatal("expected current receipt", err)
	}
}

type delayedLocations struct {
	start chan struct{}
	stop  chan struct{}
}

func (r delayedLocations) ListObjects(ctx context.Context, _ kube.Resource, _, _ string) ([]map[string]any, error) {
	close(r.start)
	<-ctx.Done()
	close(r.stop)
	return nil, ctx.Err()
}

type tickNotification chan struct{}

func (n tickNotification) Scan(context.Context, ScanTarget) (Observation, error) {
	select {
	case n <- struct{}{}:
	default:
	}
	return Observation{}, nil
}

func TestLocationReadDoesNotBlockBackupOrOutliveLeader(t *testing.T) {
	users, _ := locationFixtures(1)
	updates := make(tickNotification, 1)
	read := delayedLocations{make(chan struct{}), make(chan struct{})}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	l := Loop{Scanner: updates, Owners: []string{users[0].UserID}, ObserveDaily: true, Source: &fakeSource{state: stateWith(users...)},
		Interval: 10 * time.Millisecond, Locations: &LocationCollector{Reader: read, Reporter: &locationSink{}}}
	done := make(chan error, 1)
	go func() { done <- l.Run(ctx) }()
	for _, step := range []<-chan struct{}{read.start, updates, updates} {
		select {
		case <-step:
		case <-time.After(2 * time.Second):
			t.Fatal("location and backup collectors blocked each other")
		}
	}
	cancel()
	select {
	case err := <-done:
		if !errors.Is(err, context.Canceled) {
			t.Fatal(err)
		}
	case <-time.After(2 * time.Second):
		t.Fatal("lease cancellation stuck")
	}
	select {
	case <-read.stop:
	default:
		t.Fatal("a location reader outlived the lease")
	}
}

func TestLocationNoScopeNoQueries(t *testing.T) {
	users, reader := locationFixtures(1)
	src := &fakeSource{state: stateWith(users...)}
	l := Loop{Scanner: &fakeScanner{}, ObserveDaily: true, ManagedStudents: true, Source: src, Locations: &LocationCollector{Reader: reader, Reporter: &locationSink{}}}
	if l.Run(context.Background()) == nil || len(reader.calls) != 0 || src.calls != 0 {
		t.Fatal("missing scope started observation")
	}
	l.Owners = []string{users[0].UserID}
	l.ObserveDaily = false
	ctx, cancel := context.WithTimeout(context.Background(), time.Millisecond*20)
	defer cancel()
	if !errors.Is(l.Run(ctx), context.DeadlineExceeded) || len(reader.calls) != 0 {
		t.Fatal("location read while daily observer disabled")
	}
}

// Replay the same PVC/PV/Volume that passed the backup check. No kubeconfig,
// HTTP reporter, or file contents reach this isolated test process.
func verifyReplicaReplay(t *testing.T, i int, target ScanTarget, objects map[string]any, handle string, replicas []map[string]any) {
	t.Helper()
	claim := nestedStringMap(objects, "/api/v1/namespaces/"+target.Namespace+"/persistentvolumeclaims/"+target.Claim)
	name := stringAt(claim, "spec", "volumeName")
	reader := &locationSource{calls: map[string]int{}, data: map[string][]map[string]any{
		"persistentvolumeclaims": {claim},
		"persistentvolumes":      {nestedStringMap(objects, "/api/v1/persistentvolumes/"+name)},
		"volumes":                {nestedStringMap(objects, longhornPath+"volumes/"+handle)},
		"replicas":               replicas,
	}}
	sink := &locationSink{}
	c := &LocationCollector{Reader: reader, Reporter: sink}
	user := policy.User{UserID: target.OwnerID, Namespace: target.Namespace, Home: policy.HomeProjection{
		Claim: target.Claim, Namespace: target.Namespace, Volume: name, Ready: true, Initialized: true,
		StorageClass: homeClass, BackendKind: "longhorn", CSIDriver: "driver.longhorn.io"}}
	if err := c.collect(t.Context(), []policy.User{user}, target.ObservedAt); err != nil || len(sink.rows) != 1 || sink.rows[0].Volume != name || len(sink.rows[0].Placement.Nodes) != len(replicas) {
		t.Fatalf("home %d location is unconfirmed", i)
	}
}
