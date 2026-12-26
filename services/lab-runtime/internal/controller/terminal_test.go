package controller

import (
	"testing"

	"lab.example.org/lab-runtime/internal/policy"
)

func TestPrematureTerminalReportCannotReachPolicy(t *testing.T) {
	for _, tc := range []string{"active controller", "unknown object", "new pod", "lost identity source", "always absent"} {
		t.Run(tc, func(t *testing.T) {
			k, p := &fakeKube{}, &fakePolicy{state: state(true)}
			c := newController(t, k, p)
			seedOnePod(t, c)
			ctx := t.Context()
			next, err := c.loadState(ctx)
			if err != nil {
				t.Fatal(err)
			}
			scan := func(wantTerminal bool) {
				t.Helper()
				if err := c.observe(ctx, p.state, &next); err != nil {
					t.Fatal(err)
				}
				p.mu.Lock()
				defer p.mu.Unlock()
				terminal := 0
				for _, obs := range p.observations {
					if obs.State == "missing" || obs.State == "failed" {
						terminal++
					}
				}
				if (terminal > 0) != wantTerminal || (len(p.releaseBodies) > 0) != wantTerminal {
					t.Fatalf("want terminal %v; terminal rows %d release calls %d", wantTerminal, terminal, len(p.releaseBodies))
				}
				p.observations = nil
			}
			scan(false)
			if tc != "always absent" {
				k.mu.Lock()
				p.mu.Lock()
				switch tc {
				case "active controller":
					k.objects = map[string][]map[string]any{"/apis/apps/v1/deployments": {controllerObject("Deployment", "retained")}}
				case "unknown object":
					k.pods = []map[string]any{{"metadata": map[string]any{"name": "other", "namespace": testNS, "uid": testUID}}}
				case "new pod":
					k.pods = []map[string]any{podFor(testUID, "replacement")}
				case "lost identity source":
					p.activeErr = true
				}
				p.mu.Unlock()
				k.mu.Unlock()
				scan(false)
				k.mu.Lock()
				p.mu.Lock()
				k.pods, k.objects, p.activeErr = nil, nil, false
				p.mu.Unlock()
				k.mu.Unlock()
				scan(false)
			}
			scan(true)
		})
	}
}

func TestRecoverAfterControllerStateLoss(t *testing.T) {
	const uid = "11111111-1111-4111-8111-111111111111"
	p := &fakePolicy{state: state(true), activePods: []policy.ActivePod{{Name: "dev", UID: uid, State: "running"}}}
	c := newController(t, &fakeKube{}, p)
	next := State{Observed: map[string]Observed{}}
	for range 2 {
		if err := c.observe(t.Context(), p.state, &next); err != nil {
			t.Fatal(err)
		}
	}
	p.mu.Lock()
	defer p.mu.Unlock()
	if len(p.neverCreatedCalls) != 0 || len(p.releaseBodies) != 1 || p.releaseBodies[0].ObjectUID != uid {
		t.Fatalf("missing local state must recover the running identity; never created calls=%d confirmed=%+v", len(p.neverCreatedCalls), p.releaseBodies)
	}
}

func TestReplacementWithSameNameReportsOnlyNewUID(t *testing.T) {
	const current = "33333333-3333-4333-8333-333333333333"
	k := &fakeKube{pods: []map[string]any{podFor(current, "oldB")}}
	p := &fakePolicy{state: state(true)}
	c := newController(t, k, p)
	seedOnePod(t, c)
	state, err := c.loadState(t.Context())
	if err != nil {
		t.Fatal(err)
	}
	for i := range 3 {
		if err = c.observe(t.Context(), p.state, &state); err != nil {
			t.Fatal(err)
		}
		if i == 0 {
			k.mu.Lock()
			k.pods = nil
			k.mu.Unlock()
		}
	}
	p.mu.Lock()
	defer p.mu.Unlock()
	if len(p.observations) != 2 || p.observations[1].UID != current || p.observations[1].State != "missing" ||
		len(p.releaseBodies) != 1 || p.releaseBodies[0].ObjectUID != current {
		t.Fatal("superseded UID leaked into terminal evidence", p.observations)
	}
}

func TestFailedSiblingDoesNotObscureAReplacement(t *testing.T) {
	failed := podFor("33333333-3333-4333-8333-333333333333", "old")
	failed["status"] = map[string]any{"phase": "Failed"}
	live := podFor(testUID, "current")
	for _, pods := range [][]map[string]any{{live, failed}, {failed, live}} {
		k := &fakeKube{pods: pods}
		p := &fakePolicy{state: state(true)}
		c := newController(t, k, p)
		state := State{Observed: map[string]Observed{}}
		for i := range 4 {
			if err := c.observe(t.Context(), p.state, &state); err != nil {
				t.Fatal(err)
			}
			if i == 1 {
				k.mu.Lock()
				k.pods = nil
				k.mu.Unlock()
			}
		}
		p.mu.Lock()
		if len(p.observations) != 4 || len(p.releaseBodies) != 1 || p.observations[0].State != "running" ||
			p.observations[1].State != "running" || p.observations[2].State != "missing" || p.observations[3].State != "missing" {
			t.Errorf("failed and live siblings must retire together: %+v", p.observations)
		}
		p.mu.Unlock()
	}
}

func TestTerminalRecoveryAcrossMissedAcknowledgement(t *testing.T) {
	for _, replacement := range []bool{false, true} {
		k := &fakeKube{}
		p := &fakePolicy{state: state(true), succeededPods: []policy.ActivePod{{Name: "dev", UID: testUID, State: "succeeded"}}}
		next := State{Observed: map[string]Observed{}}
		if replacement {
			// A newer same-name Pod was cached before reporting failed.
			// The next process must reconcile the UID Policy still knows.
			const newer = "33333333-3333-4333-8333-333333333333"
			failed := podFor(newer, "dev")
			failed["status"] = map[string]any{"phase": "Failed"}
			k.pods = []map[string]any{failed}
			ws := p.state.Users[0].Workspaces[0]
			next.Observed[testWS] = Observed{UID: newer, Name: "dev", BuildID: ws.BuildID, ReservationID: ws.ReservationID, SpecRevision: ws.SpecRevision}
		}
		c := newController(t, k, p)
		for range 2 {
			if err := c.observe(t.Context(), p.state, &next); err != nil {
				t.Fatal(err)
			}
		}
		p.mu.Lock()
		if len(p.neverCreatedCalls) != 0 || len(p.releaseBodies) != 1 || p.releaseBodies[0].ObjectUID != testUID ||
			len(p.observations) != 1 || p.observations[0].State != "missing" || p.observations[0].UID != testUID {
			t.Errorf("replacement=%v: observations=%v releases=%v", replacement, p.observations, p.releaseBodies)
		}
		p.mu.Unlock()
	}
}
