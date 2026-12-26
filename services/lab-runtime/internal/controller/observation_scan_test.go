package controller

import (
	"context"
	"fmt"
	"strings"
	"testing"
)

// Losing even the last collection must leave a previously seen workspace
// intact. The next successful scan is the first miss, not the second.
func TestIncompleteInventoryNeverCountsAsMissing(t *testing.T) {
	for _, path := range []string{
		"/api/v1/pods",
		"/apis/apps/v1/deployments", "/apis/apps/v1/replicasets",
		"/apis/apps/v1/statefulsets", "/apis/apps/v1/daemonsets",
		"/apis/batch/v1/jobs", "/apis/batch/v1/cronjobs",
	} {
		t.Run(path, func(t *testing.T) {
			client := &fakeKube{failList: path == "/api/v1/pods", failListFor: map[string]bool{path: true}}
			api := &fakePolicy{state: state(true)}
			ctrl := newController(t, client, api)
			seedOnePod(t, ctrl)
			ctx := context.Background()
			next, err := ctrl.loadState(ctx)
			if err != nil {
				t.Fatal(err)
			}
			if err := ctrl.observe(ctx, api.state, &next); err == nil {
				t.Fatal("expected failed list")
			}
			if ctrl.Stats().ListFailures != 1 || next.Observed[testWS].Misses != 0 || next.Observed[testWS].UID == "" {
				t.Fatal("incomplete inventory changed the evidence")
			}
			client.mu.Lock()
			client.failList, client.failListFor = false, nil
			client.mu.Unlock()
			if err := ctrl.observe(ctx, api.state, &next); err != nil {
				t.Fatal(err)
			}
			api.mu.Lock()
			defer api.mu.Unlock()
			if len(api.releases) != 0 || len(api.neverCreatedCalls) != 0 || next.Observed[testWS].Misses != 1 ||
				len(api.observations) != 1 || api.observations[0].State != "missing" {
				t.Fatal("expected one missing observation and no release")
			}
		})
	}
}

func TestReleaseRequiresAcknowledgementOfLastObservationBatch(t *testing.T) {
	for _, count := range []int{500, 501} {
		t.Run(fmt.Sprint(count), func(t *testing.T) {
			// The fake acknowledges 500 observations for every request. This is
			// correct only for the first batch. The final single row is unconfirmed.
			accepted := 500
			api := &fakePolicy{state: state(true), observationAccepted: &accepted}
			ctrl := newController(t, &fakeKube{}, api)
			ctrl.ReleaseAfterMisses = 1
			seedOnePod(t, ctrl)
			ctx := context.Background()
			next, err := ctrl.loadState(ctx)
			if err != nil {
				t.Fatal(err)
			}
			event := next.Observed[testWS]
			event.Objects = map[string]ObservedObject{}
			for i := 1; i < count; i++ {
				uid := fmt.Sprintf("33333333-3333-4333-8333-%012d", i)
				event.Objects[uid] = ObservedObject{UID: uid, Name: fmt.Sprintf("other-%d", i), BuildID: event.BuildID,
					ReservationID: event.ReservationID, SpecRevision: event.SpecRevision}
			}
			next.Observed[testWS] = event
			err = ctrl.observe(ctx, api.state, &next)
			api.mu.Lock()
			defer api.mu.Unlock()
			if len(api.observations) != count {
				t.Fatalf("got %d observations", len(api.observations))
			}
			for _, obs := range api.observations {
				if obs.ScanID == "" || obs.ScanID != api.observations[0].ScanID || !obs.ListComplete || obs.State != "missing" {
					t.Fatal("split scan or inconsistent missing observation")
				}
			}
			if count == 500 {
				if err != nil || len(api.releaseBodies) != 1 || api.releaseBodies[0].ObjectUID != event.UID {
					t.Fatalf("expected confirmed main pod release, err=%v", err)
				}
			} else if err == nil || !strings.Contains(err.Error(), "policy accepted") || len(api.releaseBodies) != 0 || next.Observed[testWS].UID != event.UID {
				t.Fatalf("must retain exact evidence on unconfirmed batch, err=%v", err)
			}
		})
	}
}

// A 200 response alone never proves that a reservation has no workload.
func TestPartialSuccessCannotReleaseAnUnseenWorkspace(t *testing.T) {
	for _, body := range []string{
		`{}`, `{"items":null}`, `{"items":[null]}`, `{"items":[{}]}`, `{"items":[{"metadata":{"name":"pod"}}]}`,
		`{"metadata":{"continue":"next","resourceVersion":"90"},"items":[]}`,
		`{"metadata":{"remainingItemCount":1},"items":[]}`,
	} {
		t.Run(body, func(t *testing.T) {
			k := &fakeKube{applies: map[string]map[string]any{},
				listBody: map[string]string{"/apis/batch/v1/cronjobs": body}}
			p := &fakePolicy{state: state(false), neverCreatedRelease: true}
			ctrl := newController(t, k, p)
			for range 2 {
				if _, err := ctrl.Reconcile(t.Context()); err == nil {
					t.Error("incomplete response was reported as a successful scan")
				}
			}
			if len(p.neverCreatedCalls) != 0 {
				t.Fatal("released with incomplete list evidence")
			}
			prev, err := ctrl.loadState(t.Context())
			if err != nil || prev.Observed[testWS].NeverCreated != 0 {
				t.Fatal("incomplete scan counted as missing evidence")
			}
			k.mu.Lock()
			k.listBody = nil
			k.mu.Unlock()
			for range 2 {
				if _, err := ctrl.Reconcile(t.Context()); err != nil {
					t.Fatal(err)
				}
			}
			if len(p.neverCreatedCalls) != 1 {
				t.Fatal("expected one release from the subsequent complete inventories")
			}
		})
	}
}
