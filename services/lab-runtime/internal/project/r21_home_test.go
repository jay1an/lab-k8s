package project

import (
	"testing"

	"lab.example.org/lab-runtime/internal/desired"
)

func TestLonghornHomeClaimIsIndependentAndRWX(t *testing.T) {
	user := desired.User{UserID: "11111111-1111-4111-8111-111111111111", Status: "active", Tier: "basic", Revision: 1,
		Quota: desired.Quota{HomeStorageBytes: 1 << 30},
		Home: desired.Home{Claim: "home-11111111111141118111111111111111", BackendKind: "longhorn",
			StorageClass: "lab-home-longhorn", CSIDriver: "driver.longhorn.io", Requested: 2 << 30}}
	objects := UserObjects(&desired.State{}, user)
	var pvc map[string]any
	for _, object := range objects {
		if object.Resource.Plural == "persistentvolumeclaims" && object.Name == user.Home.Claim {
			pvc = object.Body
		}
		if object.Resource.Plural == "persistentvolumes" {
			t.Fatalf("Longhorn must not create a static PV: %+v", object)
		}
	}
	if pvc == nil {
		t.Fatal("the owner's Home claim was not rendered")
	}
	spec := pvc["spec"].(map[string]any)
	if spec["storageClassName"] != "lab-home-longhorn" || spec["volumeMode"] != "Filesystem" {
		t.Fatalf("home class/mode = %+v", spec)
	}
	if len(spec["accessModes"].([]any)) != 1 || spec["accessModes"].([]any)[0] != "ReadWriteMany" {
		t.Fatalf("home access mode = %+v", spec["accessModes"])
	}
	meta := pvc["metadata"].(map[string]any)
	if _, ok := meta["ownerReferences"]; ok {
		t.Fatal("the Home claim must not be owned by a workspace object")
	}
	requests := spec["resources"].(map[string]any)["requests"].(map[string]any)["storage"]
	if requests != bytesQuantity(2<<30) {
		t.Fatalf("home request = %v, want the approved 2GiB", requests)
	}
	// A second workspace of the same owner reuses the same single claim.
	again := UserObjects(&desired.State{}, user)
	claims := 0
	for _, object := range again {
		if object.Resource.Plural == "persistentvolumeclaims" && object.Name == user.Home.Claim {
			claims++
		}
	}
	if claims != 1 {
		t.Fatalf("home claims = %d, want 1 per owner", claims)
	}
}

func TestNonLonghornHomeDoesNotCreateAClaim(t *testing.T) {
	user := desired.User{UserID: "11111111-1111-4111-8111-111111111111", Status: "active",
		Home: desired.Home{Claim: "home-legacy", BackendKind: "nfs"}}
	for _, object := range UserObjects(&desired.State{}, user) {
		if object.Resource.Plural == "persistentvolumeclaims" && object.Name == "home-legacy" {
			t.Fatal("legacy NFS Home must keep its existing ownership path")
		}
	}
}
