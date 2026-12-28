package controller

import (
	"context"
	"strings"
	"testing"

	"lab.example.org/lab-runtime/internal/project"
)

const projectedNamespacePath = "/api/v1/namespaces/" + testNS

func readyNamespaceFixture(t *testing.T) (*Controller, *projectionAPI, *fakePolicy) {
	t.Helper()
	c, api, p := projectionFixture(t)
	reconcileStudents(t, c)
	p.mu.Lock()
	defer p.mu.Unlock()
	for i := range p.state.Users {
		p.state.Users[i].NamespaceReady = true
	}
	return c, api, p
}

func TestBatchSnapshotCannotAuthorizeRepairAfterNamespaceChanges(t *testing.T) {
	c, api, _ := readyNamespaceFixture(t)
	before := c.Stats().ProjectionWrites
	api.mu.Lock()
	token := api.objects[projectedNamespacePath+"/serviceaccounts/default"]
	token["automountServiceAccountToken"] = true
	nestedMap(token, "metadata")["resourceVersion"] = "drift"
	api.afterNamespaceList = func() {
		meta := nestedMap(api.objects[projectedNamespacePath], "metadata")
		meta["uid"] = "same-name-replacement"
		meta["resourceVersion"] = "after-list"
	}
	api.mu.Unlock()

	rows, err := c.Reconcile(context.Background())
	if err == nil || !strings.Contains(err.Error(), "namespace "+testNS+" changed") || len(rows) != 2 || rows[0].Ready || !rows[1].Ready {
		t.Fatalf("first change not stopped independently: %v %+v", err, rows)
	}
	if c.Stats().ProjectionWrites != before {
		t.Fatal("unexpected write from outdated namespace proof")
	}
	// A subsequent pass must obtain a new proof and repair the desired state.
	if reconcileStudents(t, c).ProjectionWrites <= before {
		t.Fatal("no retry")
	}
	api.mu.Lock()
	defer api.mu.Unlock()
	if api.objects[projectedNamespacePath+"/serviceaccounts/default"]["automountServiceAccountToken"] != false {
		t.Fatal("token setting not repaired")
	}
}

func TestNamespaceBatchFallbackIsCurrentAndPerUser(t *testing.T) {
	for _, mode := range []string{"list-denied", "revision", "owner", "label", "uid", "missing", "deleting", "version"} {
		t.Run(mode, func(t *testing.T) {
			c, api, _ := readyNamespaceFixture(t)
			api.mu.Lock()
			m := nestedMap(api.objects[projectedNamespacePath], "metadata")
			switch mode {
			case "list-denied":
				api.unavailable = "namespaces"
			case "revision":
				nestedMap(m, "annotations")[project.RevisionAnno] = "9000000"
			case "owner":
				nestedMap(m, "labels")[project.OwnerIDLabel] = "other"
			case "label":
				delete(nestedMap(m, "labels"), project.ManagedByLabel)
			case "uid":
				m["uid"] = "new-uid"
			case "missing":
				delete(api.objects, projectedNamespacePath)
			case "deleting":
				m["deletionTimestamp"] = "2026-12-01T00:00:00Z"
			case "version":
				m["resourceVersion"] = "new"
			}
			api.namespaceGets = 0
			api.mu.Unlock()
			before := c.Stats()
			rows, err := c.Reconcile(context.Background())
			if err != nil {
				t.Fatal(err)
			}
			after := c.Stats()
			api.mu.Lock()
			defer api.mu.Unlock()
			want := 1
			if mode == "list-denied" {
				want = 2
			}
			if api.namespaceLists != 1 || api.namespaceGets != want {
				t.Fatalf("lists=%d gets=%d", api.namespaceLists, api.namespaceGets)
			}
			if mode == "revision" && (after.StaleSkipped != before.StaleSkipped+1 || rows[0].Applied != 0) {
				t.Fatal("older state applied")
			}
			if mode == "list-denied" && (after.VersionListFailures != before.VersionListFailures+1 || after.ProjectionWrites != before.ProjectionWrites) {
				t.Fatal("failed inventory skipped checks or forced new writes")
			}
		})
	}
}
