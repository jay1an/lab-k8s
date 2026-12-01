package project

import (
	"testing"

	"lab.example.org/lab-runtime/internal/desired"
)

func publicQuota(t *testing.T, homeGiB int64, claims []string) (string, string) {
	t.Helper()
	u := desired.User{UserID: "11111111-1111-4111-8111-111111111111", Status: desired.StatusActive,
		Quota: desired.Quota{CPUMillicores: 1000, MemoryBytes: 1 << 30, Pods: 1,
			HomeStorageBytes: homeGiB << 30}, PublicVolumeClaims: claims}
	for _, object := range UserObjects(&desired.State{}, u) {
		if object.Resource.Plural != "resourcequotas" {
			continue
		}
		hard := object.Body["spec"].(map[string]any)["hard"].(map[string]any)
		return hard["persistentvolumeclaims"].(string), hard["requests.storage"].(string)
	}
	t.Fatal("quota not rendered")
	return "", ""
}

func TestPublicClaimsAddFixedPVCQuota(t *testing.T) {
	cases := []struct {
		home   int64
		claims []string
		pvc    string
		store  string
	}{
		{1, nil, "1", "1073741824"},
		{1, []string{"models"}, "2", "2147483648"},
		{1, []string{"models", "datasets"}, "3", "3221225472"},
		{100, []string{"models", "datasets"}, "3", "109521666048"},
		{1, []string{"models", "models", "backup", "/nas"}, "2", "2147483648"},
	}
	for _, tc := range cases {
		pvc, storage := publicQuota(t, tc.home, tc.claims)
		if pvc != tc.pvc || storage != tc.store {
			t.Fatalf("home=%d claims=%v got %s/%s want %s/%s", tc.home, tc.claims, pvc, storage, tc.pvc, tc.store)
		}
	}
}

func TestPublicClaimsRespectSuspendedAndSSD(t *testing.T) {
	u := desired.User{UserID: "11111111-1111-4111-8111-111111111111", Status: desired.StatusSuspended,
		Quota: desired.Quota{HomeStorageBytes: 1 << 30}, PublicVolumeClaims: []string{"models", "datasets"}}
	for _, object := range UserObjects(&desired.State{}, u) {
		if object.Resource.Plural == "resourcequotas" {
			hard := object.Body["spec"].(map[string]any)["hard"].(map[string]any)
			if hard["persistentvolumeclaims"] != "0" || hard["requests.storage"] != "0" {
				t.Fatalf("suspended quota changed: %+v", hard)
			}
		}
	}
	// Existing SSD accounting remains additive with public entries.
	u = desired.User{UserID: "11111111-1111-4111-8111-111111111111", Status: desired.StatusActive,
		Quota: desired.Quota{HomeStorageBytes: 1 << 30}, PublicVolumeClaims: []string{"models"},
		SSD: &desired.SSD{CapacityBytes: 2 << 30}}
	got := map[string]bool{}
	for _, object := range UserObjects(&desired.State{}, u) {
		if object.Resource.Plural == "resourcequotas" {
			hard := object.Body["spec"].(map[string]any)["hard"].(map[string]any)
			got[hard["persistentvolumeclaims"].(string)] = true
			got[hard["requests.storage"].(string)] = true
		}
	}
	if !got["3"] || !got["4294967296"] {
		t.Fatalf("Home+SSD+public quota = %v, want 3 PVC / 4Gi", got)
	}
}
