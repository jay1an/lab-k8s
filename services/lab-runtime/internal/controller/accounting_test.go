package controller

import (
	"context"
	"testing"
)

func TestAccountingObservationUsesSamePeakAsAdmission(t *testing.T) {
	pod := podFor("11111111-1111-4111-8111-111111111111", "pod")
	container := func(name, cpu, memory string) map[string]any {
		return map[string]any{"name": name, "resources": map[string]any{
			"requests": map[string]any{"cpu": cpu, "memory": memory},
		}}
	}
	side := container("side", "250m", "64Mi")
	side["restartPolicy"] = "Always"
	pod["spec"] = map[string]any{
		"containers":     []any{container("dev", "123456789n", "128Mi")},
		"initContainers": []any{side, container("prepare", "2", "256Mi")},
	}
	api := &fakePolicy{state: state(true)}
	ctrl := newController(t, &fakeKube{pods: []map[string]any{pod}}, api)
	for i, want := range []struct{ cpu, memory int64 }{{2250, 320 << 20}, {124, 128 << 20}} {
		if i == 1 {
			delete(nestedMap(pod, "spec"), "initContainers")
		}
		scan := ctrl.newObservationScan(api.state, &State{Observed: map[string]Observed{}})
		scan.collectPods([]map[string]any{pod})
		if len(scan.reports) != 1 || scan.reports[0].CPU != want.cpu || scan.reports[0].Memory != want.memory {
			t.Errorf("want %+v, got %+v", want, scan.reports)
		}
	}
}

func TestAccountingMalformedUsageDoesNotReleaseOrCountAsMissing(t *testing.T) {
	ctx := context.Background()
	pod := podFor("22222222-2222-4222-8222-222222222222", "old2")
	requests := map[string]any{"cpu": "not a quantity"}
	pod["spec"] = map[string]any{"containers": []any{
		map[string]any{"name": "dev", "resources": map[string]any{"requests": requests}},
	}}
	api := &fakePolicy{state: state(true)}
	ctrl := newController(t, &fakeKube{applies: map[string]map[string]any{}, pods: []map[string]any{pod}}, api)
	ctrl.ReleaseAfterMisses = 1
	seedTwoPods(t, ctrl)
	for _, invalid := range []any{"x", "-500m", true, nil} {
		requests["cpu"] = invalid
		if _, err := ctrl.Reconcile(ctx); err != nil {
			t.Fatal(err)
		}
		next, err := ctrl.Store.Load(ctx)
		if err != nil {
			t.Fatal(err)
		}
		if len(api.observations) != 0 || len(api.releaseBodies) != 0 || next.Observed[testWS].Misses != 0 {
			t.Fatalf("malformed request used as evidence: reports=%d releases=%d misses=%d", len(api.observations), len(api.releaseBodies), next.Observed[testWS].Misses)
		}
	}
	requests["cpu"] = "500m"
	if _, err := ctrl.Reconcile(ctx); err != nil {
		t.Fatal(err)
	}
	if len(api.observations) != 1 || api.observations[0].CPU != 500 {
		t.Fatalf("fresh observation not recovered: %+v", api.observations)
	}
}

func TestAccountingCapacityRequiresExactBytes(t *testing.T) {
	for raw, want := range map[string]int64{"10Gi": 10 << 30, "10737418240": 10 << 30, "1.5Gi": 1536 << 20,
		"10G": 10000000000, "10737418240.000000001": 0, "-10Gi": 0, "": 0} {
		if got := quantityBytes(raw); got != want {
			t.Errorf("quantityBytes(%q)=%d want %d", raw, got, want)
		}
	}
}
