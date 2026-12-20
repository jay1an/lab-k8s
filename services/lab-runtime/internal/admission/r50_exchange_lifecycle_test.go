package admission

import (
	"context"
	"encoding/json"
	"testing"

	"lab.example.org/lab-runtime/internal/decision"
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

func rawR50Pod(t *testing.T, w *Workload, labels map[string]any) json.RawMessage {
	t.Helper()
	specRaw, err := json.Marshal(w.PodSpec)
	if err != nil {
		t.Fatal(err)
	}
	var spec map[string]any
	if err := json.Unmarshal(specRaw, &spec); err != nil {
		t.Fatal(err)
	}
	obj := map[string]any{"apiVersion": "v1", "kind": "Pod", "metadata": map[string]any{
		"name": "ws", "namespace": testNamespace, "labels": labels}, "spec": spec}
	raw, _ := json.Marshal(obj)
	return raw
}

func TestR50RevokedWorkspaceStopScaleAllowedButNewMountDenied(t *testing.T) {
	labels := map[string]any{project.StorageIDLabel: r50ID, project.ExchangeGenerationLabel: "1"}
	w := r50Workload(t, "ready", "/exchange", false, labels)
	c := r50Constraints("revoked")
	c.Exchange.Generation = 2 // Policy revoked generation 2; old workspace Pod still carries build generation 1.
	raw := rawR50Pod(t, w, labels)
	update := &admissionRequest{Kind: groupVersionKind{Kind: "Pod"}, Namespace: testNamespace, Operation: "UPDATE", Object: raw, OldObject: raw}
	if v := staticViolationsForRequest(update, w, c, testOwner, testWorkspace); len(v) != 0 {
		t.Fatalf("revoked stop/scale update denied: %v", v)
	}
	if v := StaticViolations(w, decision.Constraints{PreSecurity: true}); len(v) != 0 {
		t.Fatalf("pre-security denied an exchange mount before Policy: %v", v)
	}
	// A new mount/create under revocation is still denied.
	create := &admissionRequest{Kind: groupVersionKind{Kind: "Pod"}, Namespace: testNamespace, Operation: "CREATE", Object: raw}
	if v := staticViolationsForRequest(create, w, c, testOwner, testWorkspace); len(v) == 0 {
		t.Fatal("new exchange mount allowed under revocation")
	}
	// Changing the mount shape (e.g. adding a second claim mount) is not an
	// existing stop/scale update and remains denied.
	changed := r50Workload(t, "ready", "/exchange", false, labels)
	changed.PodSpec.Containers[0].VolumeMounts = append(changed.PodSpec.Containers[0].VolumeMounts, VolumeMount{Name: "exchange", MountPath: "/exchange", SubPath: "files"})
	changedRaw := rawR50Pod(t, changed, labels)
	bad := &admissionRequest{Kind: groupVersionKind{Kind: "Pod"}, Namespace: testNamespace, Operation: "UPDATE", Object: changedRaw, OldObject: raw}
	if v := staticViolationsForRequest(bad, changed, c, testOwner, testWorkspace); len(v) == 0 {
		t.Fatal("revoked update changed mount shape")
	}
}

func TestR50FullReviewRevokedWorkspaceStopUpdateAllowed(t *testing.T) {
	labels := map[string]any{
		project.StorageIDLabel: r50ID, project.ExchangeGenerationLabel: "1",
		project.OwnerIDLabel: testOwner, project.WorkspaceIDLabel: testWorkspace,
		"lab.example/build-id":       "99999999-9999-4999-8999-999999999999",
		"lab.example/reservation-id": "88888888-8888-4888-8888-888888888888",
		"lab.example/spec-revision":  "1",
	}
	w := r50Workload(t, "ready", "/exchange", false, labels)
	raw := rawR50Pod(t, w, labels)
	var obj map[string]any
	if err := json.Unmarshal(raw, &obj); err != nil {
		t.Fatal(err)
	}
	server, ns := newFakeAPI(t)
	defer server.Close()
	ann := ns["metadata"].(map[string]any)["annotations"].(map[string]any)
	ann[project.ExchangePhaseAnno] = "revoked"
	ann[project.ExchangeGenerationAnno] = "2"
	client, err := kube.New(server.URL, "", nil)
	if err != nil {
		t.Fatal(err)
	}
	p := &fakeProvider{verdict: decision.Decision{Allow: true, Constraints: decision.Constraints{Exchange: &decision.ExchangeMount{
		StorageID: r50ID, Claim: "exchange-" + r50ID, PosixUID: 31011, CapacityBytes: 10 << 30, Generation: 2, Phase: "revoked"}}}}
	h := &Handler{Client: client, Decisions: p, Namespace: "lab-runtime-system", ServiceAccount: "lab-runtime",
		ProvisionerNamespace: "lab-coder-pilot", ProvisionerServiceAccount: "coder"}
	req := requestFor("Pod", obj, provisioner)
	req.Kind.Group = ""
	req.Operation = "UPDATE"
	req.OldObject = raw
	if out := h.Review(context.Background(), req); !out.Allowed {
		t.Fatalf("revoked stop/scale update rejected: %+v", out.Status)
	}
	// A new Pod with the same exchange claim is not an existing stop/scale update.
	create := requestFor("Pod", obj, provisioner)
	create.Kind.Group = ""
	if out := h.Review(context.Background(), create); out.Allowed {
		t.Fatal("new mount allowed after revocation")
	}
}
