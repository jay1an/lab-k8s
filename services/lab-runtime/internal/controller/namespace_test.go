package controller

import (
	"context"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/project"
)

func TestNamespaceGenerationRecordsSettingsInsteadOfTicks(t *testing.T) {
	path := "/api/v1/namespaces/" + testNS
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}}
	policyAPI := &fakePolicy{state: state(false)}
	ctrl := newController(t, kubeAPI, policyAPI)
	now := ctrl.Now()
	ctrl.Now = func() time.Time { return now }
	apply := func() string {
		t.Helper()
		status, err := ctrl.Reconcile(context.Background())
		if err != nil || len(status) != 1 || !status[0].Ready || status[0].Applied == 0 {
			t.Fatalf("reconcile: %v %+v", err, status)
		}
		live := kubeAPI.applied(path)
		// fakeKube stores the GET and PATCH views separately.
		kubeAPI.applies["namespace/"+testNS] = live
		return nestedMap(nestedMap(live, "metadata"), "annotations")[project.GeneratedAtAnno].(string)
	}
	stamp := apply()
	now = now.Add(2 * time.Second)
	if got := apply(); got != stamp {
		t.Fatalf("unchanged namespace timestamp changed from %s to %s", stamp, got)
	}
	now = now.Add(2 * time.Second)
	policyAPI.state.Users[0].Revision++
	if got := apply(); got != now.Format(time.RFC3339) {
		t.Fatalf("new revision did not update timestamp: %s", got)
	}
}

func TestPreserveTimeRepairsDriftAndOptionalRemovals(t *testing.T) {
	now := time.Date(2026, 12, 23, 12, 0, 0, 0, time.UTC)
	namespace := func(stamp string) map[string]any {
		return map[string]any{"metadata": map[string]any{
			"name": testNS, "labels": map[string]any{project.OwnerTierLabel: "basic"},
			"annotations": map[string]any{project.GeneratedAtAnno: stamp, project.RevisionAnno: "6"},
		}}
	}
	previous := now.Add(-time.Hour).Format(time.RFC3339)
	fresh := now.Format(time.RFC3339)
	for _, tc := range []struct {
		name, field, key, value string
		unchanged               bool
	}{
		{"foreign label", "labels", "kubernetes.io/metadata.name", testNS, true},
		{"foreign annotation", "annotations", "other.example.org/log", "note", true},
		{"owner change", "labels", project.OwnerTierLabel, "gpu", false},
		{"unsuspend", "labels", project.SuspendedLabel, "true", false},
		{"stopped workspaces", "annotations", project.WorkspaceIDsAnno, "prior", false},
		{"withdrawn exchange", "annotations", project.ExchangeClaimAnno, "claim", false},
		{"bad clock", "annotations", project.GeneratedAtAnno, "old", false},
		{"future clock", "annotations", project.GeneratedAtAnno, now.Add(time.Minute).Format(time.RFC3339), false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			live, next := namespace(previous), namespace(fresh)
			nestedMap(nestedMap(live, "metadata"), tc.field)[tc.key] = tc.value
			preserveProjectionTime(live, next, now)
			want := fresh
			if tc.unchanged {
				want = previous
			}
			if got := nestedMap(nestedMap(next, "metadata"), "annotations")[project.GeneratedAtAnno]; got != want {
				t.Errorf("got %v, want %s", got, want)
			}
		})
	}
}
