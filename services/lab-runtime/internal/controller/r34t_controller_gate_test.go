package controller

import (
	"context"
	"testing"

	"lab.example.org/lab-runtime/internal/project"
)

func controllerObject(kind, name string) map[string]any {
	return map[string]any{"metadata": map[string]any{
		"name": name, "namespace": testNS, "uid": kind + "-uid",
		"labels": map[string]any{project.WorkspaceIDLabel: testWS},
	}}
}

func TestControllerStillPresentBlocksRelease(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}, objects: map[string][]map[string]any{
		"/apis/apps/v1/deployments": {controllerObject("Deployment", "old-deployment")},
	}}
	policyAPI := &fakePolicy{state: state(true)}
	accepted := 2
	policyAPI.observationAccepted = &accepted
	ctrl := newController(t, kubeAPI, policyAPI)
	ctrl.ReleaseAfterMisses = 1
	seedTwoPods(t, ctrl)
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	policyAPI.mu.Lock()
	if len(policyAPI.releaseBodies) != 0 {
		t.Fatalf("controller present released reservation: %+v", policyAPI.releaseBodies)
	}
	for _, o := range policyAPI.observations {
		if o.State == "missing" {
			t.Fatalf("terminal missing submitted while controller remains: %+v", o)
		}
	}
	policyAPI.mu.Unlock()
	// Remove the final controller; a complete empty scan can now release.
	kubeAPI.mu.Lock()
	kubeAPI.objects = map[string][]map[string]any{}
	kubeAPI.mu.Unlock()
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	policyAPI.mu.Lock()
	defer policyAPI.mu.Unlock()
	if len(policyAPI.releaseBodies) != 1 {
		t.Fatalf("after controller removal release = %+v", policyAPI.releaseBodies)
	}
	found := false
	for _, o := range policyAPI.observations {
		if o.State == "missing" {
			found = true
		}
	}
	if !found {
		t.Fatal("missing evidence was not submitted after controller removal")
	}
}

func TestFailedPodTerminalEvidenceGated(t *testing.T) {
	pod := podFor("22222222-2222-4222-8222-222222222222", "old-failed")
	pod["status"] = map[string]any{"phase": "Failed"}
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}, pods: []map[string]any{pod}, objects: map[string][]map[string]any{
		"/apis/apps/v1/deployments": {controllerObject("Deployment", "old-deployment")},
	}}
	policyAPI := &fakePolicy{state: state(true)}
	accepted := 1
	policyAPI.observationAccepted = &accepted
	ctrl := newController(t, kubeAPI, policyAPI)
	ctrl.ReleaseAfterMisses = 1
	seedOnePod(t, ctrl)
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	policyAPI.mu.Lock()
	for _, o := range policyAPI.observations {
		if o.State == "failed" {
			t.Fatalf("failed evidence submitted while controller remains: %+v", o)
		}
	}
	policyAPI.mu.Unlock()
	kubeAPI.mu.Lock()
	kubeAPI.objects = map[string][]map[string]any{}
	kubeAPI.mu.Unlock()
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	policyAPI.mu.Lock()
	defer policyAPI.mu.Unlock()
	found := false
	for _, o := range policyAPI.observations {
		if o.State == "failed" {
			found = true
		}
	}
	if !found {
		t.Fatal("failed evidence was not submitted after controller removal")
	}
	if len(policyAPI.releaseBodies) != 0 {
		t.Fatal("failed terminal evidence must use normal Policy expiry, not direct release")
	}
}
