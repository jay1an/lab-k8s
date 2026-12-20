package admission

import (
	"context"
	"encoding/json"
	"strings"
	"testing"

	"lab.example.org/lab-runtime/internal/project"
)

func TestR50ExchangeDynamicPVAndControllerUpdate(t *testing.T) {
	h, server := newHandler(t, &fakeProvider{})
	defer server.Close()
	id := "11111111111111111111111111111111"
	pv := map[string]any{"apiVersion": "v1", "kind": "PersistentVolume", "metadata": map[string]any{"name": "pvc-00000000-0000-0000-0000-000000000065"},
		"spec": map[string]any{"storageClassName": project.ExchangeStorageClass, "persistentVolumeReclaimPolicy": "Retain", "accessModes": []any{"ReadWriteMany"},
			"capacity": map[string]any{"storage": "10Gi"}, "claimRef": map[string]any{"name": "exchange-" + id, "namespace": testNamespace, "uid": "00000000-0000-0000-0000-000000000065"},
			"csi": map[string]any{"driver": "driver.longhorn.io", "volumeHandle": "pvc-00000000-0000-0000-0000-000000000065"}}}
	raw, _ := json.Marshal(pv)
	req := &admissionRequest{Kind: groupVersionKind{Kind: "PersistentVolume"}, Operation: "CREATE", Object: raw,
		UserInfo: userInfo{Username: "system:serviceaccount:longhorn-system:longhorn-csi-service-account"}}
	if resp := h.Review(context.Background(), req); !resp.Allowed {
		t.Fatalf("dynamic exchange PV rejected: %+v", resp.Status)
	}
	req.UserInfo.Username = "system:serviceaccount:longhorn-system:other-account"
	if resp := h.Review(context.Background(), req); resp.Allowed {
		t.Fatal("foreign longhorn-system account created exchange PV")
	}
	oldPV, _ := json.Marshal(pv)
	req.Operation = "UPDATE"
	req.OldObject = oldPV
	req.UserInfo.Username = "system:serviceaccount:kube-system:persistent-volume-binder"
	if resp := h.Review(context.Background(), req); !resp.Allowed {
		t.Fatalf("controller update rejected: %+v", resp.Status)
	}
	// Ordinary home PVs must pass untouched through the same handler.
	home := map[string]any{"apiVersion": "v1", "kind": "PersistentVolume", "metadata": map[string]any{"name": "pvc-home"},
		"spec": map[string]any{"storageClassName": "lab-home-longhorn", "accessModes": []any{"ReadWriteMany"}}}
	homeRaw, _ := json.Marshal(home)
	req = &admissionRequest{Kind: groupVersionKind{Kind: "PersistentVolume"}, Operation: "CREATE", Object: homeRaw,
		UserInfo: userInfo{Username: "system:serviceaccount:longhorn-system:longhorn-csi-service-account"}}
	if resp := h.Review(context.Background(), req); !resp.Allowed {
		t.Fatalf("ordinary home PV blocked: %+v", resp.Status)
	}
}

func bootstrapPod() map[string]any {
	id := "11111111111111111111111111111111"
	image := "lab.local/lab-exchange-bootstrap@sha256:" + strings.Repeat("a", 64)
	return map[string]any{"apiVersion": "v1", "kind": "Pod", "metadata": map[string]any{"name": "exchange-bootstrap-" + id, "namespace": testNamespace,
		"labels": map[string]any{"app": "lab-exchange-bootstrap", project.StorageIDLabel: id, project.BootstrapGenerationLabel: "1", project.OwnerIDLabel: testOwner}},
		"spec": map[string]any{"automountServiceAccountToken": false, "enableServiceLinks": false, "restartPolicy": "Never",
			"nodeSelector":    map[string]any{"lab.example/role": "compute"},
			"securityContext": map[string]any{"runAsNonRoot": true, "runAsUser": 31011, "runAsGroup": 31011, "fsGroup": 31011},
			"containers": []any{map[string]any{"name": "bootstrap", "image": image,
				"args":            []any{"31011", "31011", id, "exchange-" + id, testOwner, "00000000-0000-0000-0000-000000000065", "pvc-00000000-0000-0000-0000-000000000065", "1"},
				"securityContext": map[string]any{"runAsNonRoot": true, "runAsUser": 31011, "runAsGroup": 31011, "allowPrivilegeEscalation": false, "readOnlyRootFilesystem": true, "capabilities": map[string]any{"drop": []any{"ALL"}}},
				"resources":       map[string]any{"requests": map[string]any{"cpu": "100m", "memory": "128Mi", "ephemeral-storage": "64Mi"}, "limits": map[string]any{"cpu": "250m", "memory": "256Mi", "ephemeral-storage": "128Mi"}},
				"volumeMounts":    []any{map[string]any{"name": "bootstrap", "mountPath": "/bootstrap"}}}},
			"volumes": []any{map[string]any{"name": "bootstrap", "persistentVolumeClaim": map[string]any{"claimName": "exchange-" + id}}}}}
}

func TestR50ExchangeBootstrapFullHandler(t *testing.T) {
	h, server := newHandler(t, &fakeProvider{})
	defer server.Close()
	h.ExchangePublisherNamespace, h.ExchangePublisherServiceAccount = "lab-publisher", "exchange"
	h.ExchangeBootstrapImage = "lab.local/lab-exchange-bootstrap@sha256:" + strings.Repeat("a", 64)
	req := requestFor("Pod", bootstrapPod(), "system:serviceaccount:lab-publisher:exchange")
	if resp := h.Review(context.Background(), req); !resp.Allowed {
		t.Fatalf("bootstrap rejected: %+v", resp.Status)
	}
	bad := bootstrapPod()
	bad["spec"].(map[string]any)["containers"].([]any)[0].(map[string]any)["command"] = []any{"/bin/sh"}
	if resp := h.Review(context.Background(), requestFor("Pod", bad, "system:serviceaccount:lab-publisher:exchange")); resp.Allowed {
		t.Fatal("bootstrap command override accepted")
	}
	for name, resources := range map[string]map[string]any{
		"below-limitrange": {"requests": map[string]any{"cpu": "50m", "memory": "64Mi", "ephemeral-storage": "64Mi"},
			"limits": map[string]any{"cpu": "250m", "memory": "256Mi", "ephemeral-storage": "128Mi"}},
		"above-contract": {"requests": map[string]any{"cpu": "100m", "memory": "128Mi", "ephemeral-storage": "64Mi"},
			"limits": map[string]any{"cpu": "500m", "memory": "512Mi", "ephemeral-storage": "256Mi"}},
	} {
		bad := bootstrapPod()
		bad["spec"].(map[string]any)["containers"].([]any)[0].(map[string]any)["resources"] = resources
		if resp := h.Review(context.Background(), requestFor("Pod", bad, "system:serviceaccount:lab-publisher:exchange")); resp.Allowed {
			t.Fatalf("bootstrap %s resources accepted", name)
		}
	}
	// The scheduler may bind the controlled bootstrap Pod; an ordinary caller may not.
	bind := &admissionRequest{Kind: groupVersionKind{Kind: "Pod"}, Namespace: testNamespace, Operation: "CREATE", SubResource: "binding",
		UserInfo: userInfo{Username: "system:kube-scheduler"}}
	if resp := h.Review(context.Background(), bind); !resp.Allowed {
		t.Fatalf("scheduler binding rejected: %+v", resp.Status)
	}
}
