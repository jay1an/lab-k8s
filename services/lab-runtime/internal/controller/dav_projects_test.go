package controller

import (
	"strings"
	"testing"

	"lab.example.org/lab-runtime/internal/davrelease"
	"lab.example.org/lab-runtime/internal/desired"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

func TestProjectsOnRegisteredHome(t *testing.T) {
	state := studentState()
	u := &state.Users[0]
	u.Home.Ready = true
	u.Home.Initialized = true
	u.Home.Volume = "pvc-22222222-2222-4222-8222-222222222222"
	u.ProjectViewID = strings.Repeat("1", 32)
	if err := u.Validate(); err != nil {
		t.Fatal(err)
	}
	b := davrelease.Projects{ID: u.ProjectViewID, UID: *u.Home.UID, Claim: u.Home.Claim, Handle: u.Home.Volume}
	spec, err := b.Pod()
	if err != nil {
		t.Fatal(err)
	}
	dep, rs, pod := davChainFixture(t)
	for _, obj := range []map[string]any{dep, rs} {
		nestedMap(nestedMap(obj, "spec"), "template")["spec"] = davClone(spec)
	}
	pod["spec"] = davClone(spec)
	nestedMap(pod, "spec")["nodeName"] = "compute"
	image := asSlice(spec["containers"])[0].(map[string]any)["image"].(string)
	c := Controller{ExchangeDAVImage: image}
	trusted := func() int {
		return len(c.trustedDAVObjects(map[string]policy.User{testNS: *u}, []map[string]any{dep}, []map[string]any{rs}, []map[string]any{pod}))
	}
	if trusted() != 3 {
		t.Fatal("valid project-only service missing from protected chain")
	}
	nestedMap(pod, "spec")["hostNetwork"] = true
	if trusted() != 2 {
		t.Fatal("unapproved pod trusted")
	}
	delete(nestedMap(pod, "spec"), "hostNetwork")
	u.Home.Volume = "pvc-22222222-2222-4222-8222-888888888888"
	if trusted() != 0 {
		t.Fatal("stale binding trusted")
	}
	u.Home.Volume = b.Handle
	for _, retained := range []bool{false, true} {
		if retained {
			id := strings.Repeat("2", 32)
			u.Exchange = &policy.ExchangeProjection{Claim: "exchange-" + id, StorageID: id, PosixUID: b.UID, Generation: 2,
				CapacityBytes: 10 << 30, Phase: "revoked"}
			u.CloudMode = "none"
		}
		if err := u.Validate(); err != nil {
			t.Fatal(err)
		}
		rendered := desiredUser(*u)
		rendered.Quota.Training = true
		seen := 0
		for _, obj := range project.UserObjects(&desired.State{}, rendered) {
			switch obj.Name {
			case testNS:
				a := nestedMap(nestedMap(obj.Body, "metadata"), "annotations")
				if a[project.ProjectViewAnno] != b.ID || a[project.ProjectHandleAnno] != b.Handle ||
					a[project.CloudModeAnno] != "projects-only" || a[project.ProjectUIDAnno] != "200001" {
					t.Fatal(a)
				}
				seen++
			case "lab-runtime-budget":
				hard := nestedMap(nestedMap(obj.Body, "spec"), "hard")
				claims := "1"
				if retained {
					claims = "2"
				}
				// The 2-core owner, initializer and DAV share one envelope regardless
				// of whether the owner also has an exchange disk.
				if rendered.Quota.CPUMillicores != 2000 || hard["requests.cpu"] != "2200m" ||
					hard["persistentvolumeclaims"] != claims || hard["limits.cpu"] != "3100m" || hard["pods"] != "4" ||
					hard["requests.ephemeral-storage"] != "335544320" {
					t.Fatal(hard)
				}
				seen++
			}
		}
		if seen != 2 {
			t.Fatal("missing namespace or budget")
		}
	}
	u.Exchange.Phase = "pending"
	if u.Validate() == nil {
		t.Fatal("accepted concurrent experiment and project-only services")
	}
	u.Exchange = nil
	u.CloudMode = ""
	u.ProjectViewID = ""
	if trusted() != 0 {
		t.Fatal("revoked service trusted")
	}
}
