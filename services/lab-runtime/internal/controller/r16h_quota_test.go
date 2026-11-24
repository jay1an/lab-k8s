package controller

import (
	"fmt"
	"testing"

	"lab.example.org/lab-runtime/internal/desired"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

func TestCoordinatorR16GSSDIsIncludedInTheActualNamespaceQuota(t *testing.T) {
	uid, gid := int64(10000), int64(10000)
	user := policy.User{UserID: testUser, Namespace: testNS, Status: "active", Tier: "basic", Revision: 1,
		Home: policy.HomeProjection{Claim: policy.HomeClaimFor(testUser), Ready: true},
		SSD: &policy.SSDProjection{OwnerID: testUser, Namespace: testNS, Status: "READY",
			Claim: "ssd-personal", PV: "ssd-pv", UID: &uid, GID: &gid, Capacity: func() *int64 { v := int64(10 << 30); return &v }()}}
	user.Quota.HomeStorageBytes = 100 << 30
	objects := project.UserObjects(&desired.State{}, desiredUser(user))
	for _, object := range objects {
		if object.Body["kind"] != "ResourceQuota" {
			continue
		}
		spec := object.Body["spec"].(map[string]any)
		hard := spec["hard"].(map[string]any)
		if got := fmt.Sprint(hard["persistentvolumeclaims"]); got != "2" {
			t.Errorf("Home + one personal SSD need two claims; got %s", got)
		}
		if got := fmt.Sprint(hard["requests.storage"]); got != fmt.Sprint(int64(110<<30)) {
			t.Errorf("Home + SSD capacity lost in the actual rendering: %s", got)
		}
		return
	}
	t.Fatal("the actual controller did not render its ResourceQuota")
}
