package controller

import (
	"context"
	"testing"

	"lab.example.org/lab-runtime/internal/project"
)

// W5 independent boundary checks on the R15K never-created release evidence.
// These do not change the product rules; they probe behaviour the R15K tests
// do not cover.

// An object that cannot be attributed to any workspace must only block the
// namespace it lives in.
func TestW5UnattributedObjectInForeignNamespaceDoesNotBlock(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}, objects: map[string][]map[string]any{
		"/apis/apps/v1/deployments": {{"metadata": map[string]any{
			"name": "foreign", "namespace": "other-ns", "uid": "ffffffff-ffff-4fff-8fff-ffffffffffff",
		}}},
	}}
	policyAPI := &fakePolicy{state: state(false), neverCreatedRelease: true}
	ctrl := newController(t, kubeAPI, policyAPI)
	for i := 0; i < 2; i++ {
		if _, err := ctrl.Reconcile(context.Background()); err != nil {
			t.Fatalf("reconcile %d: %v", i, err)
		}
	}
	if len(policyAPI.neverCreatedCalls) != 1 {
		t.Fatalf("an unattributable object in a foreign namespace blocked the refund: calls=%d", len(policyAPI.neverCreatedCalls))
	}
}

// A Deployment that belongs to a different workspace in the same namespace is
// attributed evidence, not an unattributable blocker.
func TestW5ForeignWorkspaceDeploymentDoesNotBlockTarget(t *testing.T) {
	const otherWS = "33333333-3333-4333-8333-333333333333"
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}, objects: map[string][]map[string]any{
		"/apis/apps/v1/deployments": {{"metadata": map[string]any{
			"name": "coder-other", "namespace": testNS, "uid": "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
			"labels": map[string]any{project.WorkspaceIDLabel: otherWS, project.OwnerIDLabel: testUser},
		}}},
	}}
	policyAPI := &fakePolicy{state: state(false), neverCreatedRelease: true}
	ctrl := newController(t, kubeAPI, policyAPI)
	for i := 0; i < 2; i++ {
		if _, err := ctrl.Reconcile(context.Background()); err != nil {
			t.Fatalf("reconcile %d: %v", i, err)
		}
	}
	if len(policyAPI.neverCreatedCalls) != 1 {
		t.Fatalf("another workspace's controller blocked the target refund: calls=%d", len(policyAPI.neverCreatedCalls))
	}
}

// A Pod in the managed namespace without the trusted label is unattributable
// evidence and must keep the namespace non-empty.
func TestW5UnlabeledPodBlocksRefund(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}, pods: []map[string]any{{
		"metadata": map[string]any{"name": "stray", "namespace": testNS, "uid": "dddddddd-dddd-4ddd-8ddd-dddddddddddd"},
	}}}
	policyAPI := &fakePolicy{state: state(false), neverCreatedRelease: true}
	ctrl := newController(t, kubeAPI, policyAPI)
	for i := 0; i < 3; i++ {
		if _, err := ctrl.Reconcile(context.Background()); err != nil {
			t.Fatalf("reconcile %d: %v", i, err)
		}
	}
	if len(policyAPI.neverCreatedCalls) != 0 {
		t.Fatalf("an unlabeled Pod must keep the refund withheld: %v", policyAPI.neverCreatedCalls)
	}
}
