package controller

import (
	"reflect"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/training"
)

const producerPath = "/apis/batch/v1/cronjobs"

func heartbeatSetup(t *testing.T) (*Controller, *fakeKube, *fakePolicy, *State) {
	t.Helper()
	pod := podFor(testUID, "dev")
	nestedMap(pod, "metadata")["resourceVersion"] = "v1"
	k := &fakeKube{pods: []map[string]any{pod}, getCounts: map[string]int{}}
	p := &fakePolicy{state: state(true)}
	c := newController(t, k, p)
	return c, k, p, &State{Observed: map[string]Observed{}}
}

// 30 passes at the production cadence. Every pass must read Pods and
// report the real identity. Only two need producer lookups.
func TestStableHeartbeatReadsAndReportsCurrentPods(t *testing.T) {
	c, k, p, next := heartbeatSetup(t)
	now := c.now()
	c.Now = func() time.Time { return now }
	for range 30 {
		if err := c.observe(t.Context(), p.state, next); err != nil {
			t.Fatal(err)
		}
		now = now.Add(2 * time.Second)
	}
	got := c.Stats()
	if got.PodHeartbeats != 28 || got.FullInventories != 2 || got.Observations != 30 || got.ListFailures != 0 {
		t.Fatalf("unexpected scan counts %+v", got)
	}
	k.mu.Lock()
	defer k.mu.Unlock()
	if k.getCounts["/api/v1/pods"] != 30 {
		t.Fatal(k.getCounts)
	}
	for _, path := range []string{"/apis/apps/v1/deployments", "/apis/apps/v1/replicasets", "/apis/apps/v1/daemonsets", "/apis/apps/v1/statefulsets", "/apis/batch/v1/jobs", producerPath} {
		if k.getCounts[path] != 2 {
			t.Fatal(path, k.getCounts)
		}
	}
	p.mu.Lock()
	defer p.mu.Unlock()
	ids := map[string]bool{}
	for _, o := range p.observations {
		if o.State != "running" || o.UID != testUID || o.ScanID == "" || ids[o.ScanID] || !o.ListComplete {
			t.Fatalf("not a new observation: %+v", o)
		}
		ids[o.ScanID] = true
	}
	if len(ids) != 30 || len(p.releaseBodies) != 0 || len(p.neverCreatedCalls) != 0 {
		t.Fatal("heartbeat lost evidence or issued an unrequested release")
	}
}

func TestHeartbeatFallbackRequiresAllProducers(t *testing.T) {
	for _, what := range []string{"replacement", "version", "deletion", "missing", "failed", "pending", "training", "identity", "revision", "owner", "volume", "account", "unassigned", "time reversal", "expired", "stale checkpoint", "miss", "wrong reservation", "damaged pod"} {
		t.Run(what, func(t *testing.T) {
			c, k, p, next := heartbeatSetup(t)
			observe := func() error { return c.observe(t.Context(), p.state, next) }
			if err := observe(); err != nil {
				t.Fatal(err)
			}
			k.mu.Lock()
			k.failListFor = map[string]bool{producerPath: true}
			pod := k.pods[0]
			meta := nestedMap(pod, "metadata")
			label := nestedMap(meta, "labels")
			now := c.now()
			switch what {
			case "replacement":
				meta["uid"] = "new"
			case "version":
				meta["resourceVersion"] = "v2"
			case "deletion":
				meta["deletionTimestamp"] = "2027-01-01T12:00:00Z"
			case "missing":
				k.pods = nil
			case "failed":
				nestedMap(pod, "status")["phase"] = "Failed"
			case "pending":
				nestedMap(pod, "status")["phase"] = "Pending"
			case "training":
				label[training.Label] = "unverified"
			case "identity":
				delete(meta, "resourceVersion")
			case "revision":
				p.state.Users[0].Revision++
			case "owner":
				p.state.Users[0].UserID = "changed"
			case "volume":
				p.state.Users[0].Home.Volume = "other"
			case "account":
				p.state.Users[0].Status = "disabled"
			case "unassigned":
				p.state.Users[0].Workspaces = nil
			case "time reversal":
				c.Now = func() time.Time { return now.Add(-time.Second) }
			case "expired":
				c.Now = func() time.Time { return now.Add(fullInventoryInterval) }
			case "stale checkpoint":
				next.Observed["older"] = Observed{UID: "keep"}
			case "miss":
				previous := next.Observed[testWS]
				previous.Misses = 1
				next.Observed[testWS] = previous
			case "wrong reservation":
				label["lab.example/reservation-id"] = "other"
			case "damaged pod":
				delete(pod, "spec")
			}
			k.mu.Unlock()
			before := next.clone()
			if err := observe(); err == nil || c.Stats().ListFailures != 1 || c.lastInventory != nil || !reflect.DeepEqual(*next, before) {
				t.Fatalf("missing producer inventory accepted or damaged evidence: %v %+v", err, c.Stats())
			}
			p.mu.Lock()
			defer p.mu.Unlock()
			if len(p.observations) != 1 || len(p.releaseBodies) != 0 || len(p.neverCreatedCalls) != 0 {
				t.Fatal("failed inventory was used for an observation or release")
			}
		})
	}
}

func TestHeartbeatDoesNotAdvanceAbsenceOrHideReadErrors(t *testing.T) {
	c, k, p, next := heartbeatSetup(t)
	observe := func() {
		t.Helper()
		if err := c.observe(t.Context(), p.state, next); err != nil {
			t.Fatal(err)
		}
	}
	observe()
	observe()
	k.mu.Lock()
	k.failList = true
	k.mu.Unlock()
	if err := c.observe(t.Context(), p.state, next); err == nil || c.lastInventory != nil {
		t.Fatal("Pod failure retained shortcut")
	}
	k.mu.Lock()
	k.failList = false
	k.mu.Unlock()
	observe()
	if c.Stats().FullInventories != 2 {
		t.Fatal("did not recheck after failed read")
	}
	k.mu.Lock()
	k.pods = nil
	k.mu.Unlock()
	observe()
	if next.Observed[testWS].Misses != 1 {
		t.Fatal("first absence must be a full first miss")
	}
	observe()
	p.mu.Lock()
	defer p.mu.Unlock()
	if c.Stats().FullInventories != 4 || len(p.releaseBodies) != 1 || p.releaseBodies[0].ObjectUID != testUID {
		t.Fatal("release must follow two complete scans for the original UID")
	}
}

func TestHeartbeatRequiresAcknowledgedReports(t *testing.T) {
	c, _, p, next := heartbeatSetup(t)
	observe := func() error { return c.observe(t.Context(), p.state, next) }
	p.activeMismatch = true
	if err := observe(); err != nil || c.lastInventory != nil {
		t.Fatalf("unconfirmed workspace became eligible: %v", err)
	}
	p.mu.Lock()
	p.activeMismatch = false
	p.mu.Unlock()
	if err := observe(); err != nil || c.lastInventory == nil {
		t.Fatalf("recovery failed: %v", err)
	}
	p.mu.Lock()
	p.observationAccepted = new(int)
	p.mu.Unlock()
	if err := observe(); err == nil || c.lastInventory != nil {
		t.Fatal("missed acknowledgment did not invalidate the last inventory")
	}
	p.mu.Lock()
	p.observationAccepted = nil
	p.mu.Unlock()
	if err := observe(); err != nil || c.Stats().FullInventories != 3 {
		t.Fatalf("expected fresh inventory after recovery: %v %+v", err, c.Stats())
	}
}

func TestHeartbeatEmptyWorkspaceSetAndNewReservation(t *testing.T) {
	c, k, p, next := heartbeatSetup(t)
	k.pods = nil
	saved := p.state.Users[0].Workspaces
	p.state.Users[0].Workspaces = nil
	for range 2 {
		if err := c.observe(t.Context(), p.state, next); err != nil {
			t.Fatal(err)
		}
	}
	if c.Stats().PodHeartbeats != 1 {
		t.Fatal("stable empty scope should still read Pods but skip producer lists")
	}
	// A reservation may appear without a Pod or a change to the user's
	// resource revision. Its never-created gate always needs every producer.
	p.state.Users[0].Workspaces = saved
	k.mu.Lock()
	k.failListFor = map[string]bool{producerPath: true}
	k.mu.Unlock()
	if err := c.observe(t.Context(), p.state, next); err == nil || len(next.Observed) != 0 {
		t.Fatal("advanced new reservation on partial inventory")
	}
}
