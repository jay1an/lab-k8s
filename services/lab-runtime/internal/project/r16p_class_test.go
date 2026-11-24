package project

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"lab.example.org/lab-runtime/internal/desired"
)

func TestSSDObjectsUseTheConfiguredStorageClass(t *testing.T) {
	uid, gid := int64(10001), int64(10001)
	state := &desired.State{SSDStorageClass: "lab-ssd"}
	user := desired.User{UserID: "11111111-1111-4111-8111-111111111111", Status: "active", Tier: "basic", Revision: 1,
		Quota: desired.Quota{CPUMillicores: 1000, MemoryBytes: 1 << 30, HomeStorageBytes: 100 << 30},
		Home:  desired.Home{Claim: "home-claim", Ready: true},
		SSD: &desired.SSD{SpaceID: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", BackendReady: true,
			Claim: "ssd-claim", PV: "ssd-pv", NFSServer: "10.0.0.213", NFSPath: "/data/lab-ssd/users/x",
			UID: uid, GID: gid, CapacityBytes: 10 << 30}}
	var pv, pvc map[string]any
	for _, object := range UserObjects(state, user) {
		switch object.Resource.Plural {
		case "persistentvolumes":
			pv = object.Body
		case "persistentvolumeclaims":
			pvc = object.Body
		}
	}
	if pv == nil || pvc == nil {
		t.Fatal("the SSD volume and claim must be rendered")
	}
	pvClass := pv["spec"].(map[string]any)["storageClassName"]
	pvcClass := pvc["spec"].(map[string]any)["storageClassName"]
	if pvClass != "lab-ssd" || pvcClass != "lab-ssd" {
		t.Fatalf("rendered classes = %v/%v, want lab-ssd", pvClass, pvcClass)
	}

	raw, err := os.ReadFile(filepath.Join("..", "..", "..", "..", "deploy", "lab-runtime", "storageclass-ssd.yaml"))
	if err != nil {
		t.Fatalf("read the candidate StorageClass: %v", err)
	}
	manifest := string(raw)
	if !strings.Contains(manifest, "name: lab-ssd") || !strings.Contains(manifest, "allowVolumeExpansion: true") ||
		!strings.Contains(manifest, "provisioner: nfs.csi.k8s.io") {
		t.Fatalf("candidate manifest does not match the rendered class:\n%s", manifest)
	}
}
