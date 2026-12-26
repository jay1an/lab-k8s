package project

import (
	"lab.example.org/lab-runtime/internal/desired"
)

func longhornHome(home desired.Home) bool {
	return home.BackendKind == "longhorn" || home.Enforce == "longhorn" || home.StorageClass == "lab-home-longhorn"
}

// homeObjects renders the owner's single Longhorn Home claim. It is created
// before HomeReady and never carries an ownerReference, so stopping/deleting a
// workspace cannot delete or detach it.
func homeObjects(user desired.User) []Object {
	if !longhornHome(user.Home) || user.Home.Claim == "" {
		return nil
	}
	namespace := desired.Namespace(user.UserID)
	size := user.Home.Requested
	if user.Quota.HomeStorageBytes > size {
		size = user.Quota.HomeStorageBytes
	}
	if size <= 0 {
		return nil
	}
	class := user.Home.StorageClass
	if class == "" {
		class = "lab-home-longhorn"
	}
	labels := map[string]any{PartOfLabel: PartOfValue, ManagedByLabel: ManagedByValue,
		OwnerIDLabel: user.UserID, "lab.example/home-backend": "longhorn"}
	if user.ManagedStudent && class == "lab-home-longhorn" {
		labels[RecurringSource] = "enabled"
		labels[HomeDailyLabel] = "enabled"
	}
	return []Object{{
		Resource:  PVClaimResource,
		Namespace: namespace,
		Name:      user.Home.Claim,
		Body: map[string]any{
			"apiVersion": "v1", "kind": "PersistentVolumeClaim",
			"metadata": map[string]any{"name": user.Home.Claim, "namespace": namespace, "labels": labels},
			"spec": map[string]any{
				"accessModes":      []any{"ReadWriteMany"},
				"storageClassName": class,
				"volumeMode":       "Filesystem",
				"resources":        map[string]any{"requests": map[string]any{"storage": bytesQuantity(size)}},
			},
		},
	}}
}

// ssdObjects renders the owner's single Retain RWX NFS CSI volume and its
// claim. It only runs after the backend reported ready; a second workspace of
// the same owner reuses the same objects instead of creating another disk.
func ssdObjects(user desired.User, ssdClass string) []Object {
	ssd := user.SSD
	if ssd == nil || !ssd.BackendReady || ssd.Claim == "" || ssd.PV == "" ||
		ssd.NFSServer == "" || ssd.NFSPath == "" || ssd.UID <= 0 || ssd.GID <= 0 || ssd.CapacityBytes <= 0 {
		return nil
	}
	namespace := desired.Namespace(user.UserID)
	labels := map[string]any{
		PartOfLabel: PartOfValue, ManagedByLabel: ManagedByValue,
		OwnerIDLabel: user.UserID, "lab.example/ssd-space-id": ssd.SpaceID,
	}
	capacity := bytesQuantity(ssd.CapacityBytes)
	pv := Object{
		Resource: PVResource,
		Name:     ssd.PV,
		Body: map[string]any{
			"apiVersion": "v1", "kind": "PersistentVolume",
			"metadata": map[string]any{"name": ssd.PV, "labels": labels},
			"spec": map[string]any{
				"capacity":                      map[string]any{"storage": capacity},
				"accessModes":                   []any{"ReadWriteMany"},
				"persistentVolumeReclaimPolicy": "Retain",
				"storageClassName":              ssdClass,
				"volumeMode":                    "Filesystem",
				"csi": map[string]any{
					"driver":       "nfs.csi.k8s.io",
					"volumeHandle": ssd.NFSServer + "#" + ssd.NFSPath,
					"volumeAttributes": map[string]any{
						"server": ssd.NFSServer, "share": ssd.NFSPath,
					},
				},
			},
		},
	}
	pvc := Object{
		Resource:  PVClaimResource,
		Namespace: namespace,
		Name:      ssd.Claim,
		Body: map[string]any{
			"apiVersion": "v1", "kind": "PersistentVolumeClaim",
			"metadata": map[string]any{"name": ssd.Claim, "namespace": namespace, "labels": labels},
			"spec": map[string]any{
				"accessModes":      []any{"ReadWriteMany"},
				"storageClassName": ssdClass,
				"volumeName":       ssd.PV,
				"resources":        map[string]any{"requests": map[string]any{"storage": capacity}},
			},
		},
	}
	return []Object{pv, pvc}
}
