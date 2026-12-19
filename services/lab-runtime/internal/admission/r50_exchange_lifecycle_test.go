package admission

import (
	"context"
	"encoding/json"
	"testing"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/project"
)

const r50ID = "11111111111111111111111111111111"

func r50PVC() map[string]any {
	return map[string]any{
		"apiVersion": "v1", "kind": "PersistentVolumeClaim",
		"metadata": map[string]any{
			"name": "exchange-" + r50ID, "namespace": testNamespace, "uid": "00000000-0000-0000-0000-000000000065",
			"labels": map[string]any{project.OwnerIDLabel: testOwner},
			"annotations": map[string]any{
				project.ExchangeEnabledAnno: "true", project.StorageIDLabel: r50ID,
				project.ExchangeStorageAnno: r50ID, project.BootstrapGenerationLabel: "1",
			},
		},
		"spec": map[string]any{
			"storageClassName": project.ExchangeStorageClass, "accessModes": []any{"ReadWriteMany"},
			"resources": map[string]any{"requests": map[string]any{"storage": "10Gi"}},
		},
	}
}

func TestR50ExchangeDeleteHandlesNullAndMissingObject(t *testing.T) {
	for _, enc := range []struct {
		name string
		obj  json.RawMessage
	}{{"null", json.RawMessage("null")}, {"missing", nil}} {
		t.Run(enc.name, func(t *testing.T) {
			h, server := newHandler(t, &fakeProvider{})
			defer server.Close()
			h.ExchangePublisherServiceAccount = "exchange"
			h.ExchangePublisherNamespace = "lab-publisher"
			old, _ := json.Marshal(r50PVC())
			req := &admissionRequest{Kind: groupVersionKind{Kind: "PersistentVolumeClaim"}, Namespace: testNamespace,
				Operation: "DELETE", Object: enc.obj, OldObject: old,
				UserInfo: userInfo{Username: "system:serviceaccount:kube-system:generic-garbage-collector"}}
			if resp := h.Review(context.Background(), req); !resp.Allowed {
				t.Fatalf("trusted controller delete rejected: %+v", resp.Status)
			}
			req.UserInfo.Username = "system:serviceaccount:lab-publisher:exchange"
			if resp := h.Review(context.Background(), req); resp.Allowed {
				t.Fatal("bootstrap publisher deleted an exchange PVC")
			}
		})
	}
}

func TestR50ExchangePVCRejectsStaleGenerationAndAnnotations(t *testing.T) {
	h, server := newHandler(t, &fakeProvider{})
	defer server.Close()
	h.ExchangePublisherNamespace, h.ExchangePublisherServiceAccount = "lab-publisher", "exchange"
	for name, mutate := range map[string]func(map[string]any){
		"stale-generation": func(m map[string]any) {
			m["metadata"].(map[string]any)["annotations"].(map[string]any)[project.BootstrapGenerationLabel] = "2"
		},
		"disabled": func(m map[string]any) {
			m["metadata"].(map[string]any)["annotations"].(map[string]any)[project.ExchangeEnabledAnno] = "false"
		},
		"missing-second-id": func(m map[string]any) {
			delete(m["metadata"].(map[string]any)["annotations"].(map[string]any), project.ExchangeStorageAnno)
		},
		"wrong-owner": func(m map[string]any) {
			m["metadata"].(map[string]any)["labels"].(map[string]any)[project.OwnerIDLabel] = "other"
		},
	} {
		t.Run(name, func(t *testing.T) {
			obj := r50PVC()
			mutate(obj)
			raw, _ := json.Marshal(obj)
			req := &admissionRequest{Kind: groupVersionKind{Kind: "PersistentVolumeClaim"}, Namespace: testNamespace,
				Operation: "CREATE", Object: raw, UserInfo: userInfo{Username: "system:serviceaccount:lab-publisher:exchange"}}
			if resp := h.Review(context.Background(), req); resp.Allowed {
				t.Fatal("invalid W1 PVC annotations accepted")
			}
		})
	}
}

func TestR50ExchangePVClaimRefUIDMatchesActualPVC(t *testing.T) {
	server, ns := newFakeAPI(t)
	defer server.Close()
	annotations := ns["metadata"].(map[string]any)["annotations"].(map[string]any)
	annotations[project.ExchangePVCUIDAnno] = ""
	annotations[project.ExchangeVolumeHandleAnno] = ""
	client, err := kube.New(server.URL, "", nil)
	if err != nil {
		t.Fatal(err)
	}
	h := &Handler{Client: client, Namespace: "lab-runtime-system", ServiceAccount: "lab-runtime"}
	pv := map[string]any{"apiVersion": "v1", "kind": "PersistentVolume", "metadata": map[string]any{"name": "pvc-00000000-0000-0000-0000-000000000065"},
		"spec": map[string]any{"storageClassName": project.ExchangeStorageClass, "persistentVolumeReclaimPolicy": "Retain", "accessModes": []any{"ReadWriteMany"},
			"capacity": map[string]any{"storage": "10Gi"}, "claimRef": map[string]any{"name": "exchange-" + r50ID, "namespace": testNamespace, "uid": "wrong-uid"},
			"csi": map[string]any{"driver": "driver.longhorn.io", "volumeHandle": "pvc-00000000-0000-0000-0000-000000000065"}}}
	raw, _ := json.Marshal(pv)
	req := &admissionRequest{Kind: groupVersionKind{Kind: "PersistentVolume"}, Operation: "CREATE", Object: raw,
		UserInfo: userInfo{Username: "system:serviceaccount:longhorn-system:longhorn-csi-service-account"}}
	if resp := h.Review(context.Background(), req); resp.Allowed {
		t.Fatal("PV with wrong claimRef.uid accepted")
	}
	pv["spec"].(map[string]any)["claimRef"].(map[string]any)["uid"] = "00000000-0000-0000-0000-000000000065"
	raw, _ = json.Marshal(pv)
	req.Object = raw
	if resp := h.Review(context.Background(), req); !resp.Allowed {
		t.Fatalf("PV with matching claimRef.uid rejected: %+v", resp.Status)
	}
}

func TestR50ExchangePodDeleteHandlesNullAndMissingObject(t *testing.T) {
	old, _ := json.Marshal(bootstrapPod())
	for _, enc := range []struct {
		name string
		obj  json.RawMessage
	}{{"null", json.RawMessage("null")}, {"missing", nil}} {
		t.Run(enc.name, func(t *testing.T) {
			h, server := newHandler(t, &fakeProvider{})
			defer server.Close()
			h.ExchangePublisherNamespace, h.ExchangePublisherServiceAccount = "lab-publisher", "exchange"
			req := &admissionRequest{Kind: groupVersionKind{Kind: "Pod"}, Namespace: testNamespace, Name: "exchange-bootstrap-" + r50ID,
				Operation: "DELETE", Object: enc.obj, OldObject: old,
				UserInfo: userInfo{Username: "system:serviceaccount:lab-publisher:exchange"}}
			if resp := h.Review(context.Background(), req); !resp.Allowed {
				t.Fatalf("bootstrap Pod delete rejected: %+v", resp.Status)
			}
		})
	}
}
