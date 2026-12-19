package admission

import (
	"context"
	"encoding/json"
	"testing"

	"lab.example.org/lab-runtime/internal/decision"
	"lab.example.org/lab-runtime/internal/project"
)

func r50Workload(t *testing.T, phase string, path string, readOnly bool, labels map[string]any) *Workload {
	t.Helper()
	spec := baseSpec()
	sc := securityOf(spec)
	sc["runAsUser"] = int64(31011)
	sc["runAsGroup"] = int64(31011)
	container := containerOf(spec)
	container["volumeMounts"] = []any{map[string]any{"name": "exchange", "mountPath": path, "subPath": "files", "readOnly": readOnly}}
	spec["volumes"] = []any{map[string]any{"name": "exchange", "persistentVolumeClaim": map[string]any{"claimName": "exchange-" + "11111111111111111111111111111111"}}}
	obj := map[string]any{"apiVersion": "v1", "kind": "Pod", "metadata": map[string]any{"name": "ws",
		"namespace": "coder-u-585608ca-cffb-4ccd-a426-cec3c4d5dd6e", "labels": labels}, "spec": spec}
	w, err := Parse("Pod", obj)
	if err != nil {
		t.Fatal(err)
	}
	return w
}

func r50Constraints(phase string) decision.Constraints {
	return decision.Constraints{Exchange: &decision.ExchangeMount{StorageID: "11111111111111111111111111111111",
		Claim: "exchange-" + "11111111111111111111111111111111", PosixUID: 31011, CapacityBytes: 10 << 30,
		Generation: 1, Phase: phase}}
}

func TestR50ExchangeBindingConstraints(t *testing.T) {
	labels := map[string]any{project.StorageIDLabel: "11111111111111111111111111111111", project.ExchangeGenerationLabel: "1"}
	valid := r50Workload(t, "ready", "/exchange", false, labels)
	if v := exchangeViolations(valid, r50Constraints("ready")); len(v) != 0 {
		t.Fatalf("valid exchange rejected: %v", v)
	}
	// A legacy workload without an exchange claim remains clean.
	legacy := r50Workload(t, "ready", "/exchange", false, labels)
	legacy.PodSpec.Volumes = nil
	for i := range legacy.PodSpec.Containers {
		legacy.PodSpec.Containers[i].VolumeMounts = nil
	}
	if v := exchangeViolations(legacy, decision.Constraints{}); len(v) != 0 {
		t.Fatalf("legacy workload rejected: %v", v)
	}
	// An exchange claim without a constraint, pending/revoked phases, wrong
	// path, labels and uid are all denied.
	for name, tc := range map[string]struct {
		w *Workload
		c decision.Constraints
	}{
		"no-constraint": {valid, decision.Constraints{}},
		"pending":       {valid, r50Constraints("pending")},
		"revoked":       {valid, r50Constraints("revoked")},
		"path":          {r50Workload(t, "ready", "/tmp/x", false, labels), r50Constraints("ready")},
		"readonly":      {r50Workload(t, "ready", "/exchange", true, labels), r50Constraints("ready")},
		"label":         {r50Workload(t, "ready", "/exchange", false, map[string]any{project.StorageIDLabel: "other"}), r50Constraints("ready")},
	} {
		if v := exchangeViolations(tc.w, tc.c); len(v) == 0 {
			t.Errorf("%s accepted", name)
		}
	}
}

func TestR50DAVRequiresTrustedPublisherAndReadyBinding(t *testing.T) {
	id := "11111111111111111111111111111111"
	obj := deploymentObject()
	meta := mapOf(obj, "metadata")
	meta["name"] = "exchange-dav-" + id
	spec := mapOf(mapOf(obj, "spec"), "template")
	podMeta := mapOf(spec, "metadata")
	rawLabels, _ := podMeta["labels"].(map[string]any)
	if rawLabels == nil {
		rawLabels = map[string]any{}
	}
	labels := rawLabels
	labels[project.DAVAppLabel] = project.DAVAppValue
	labels[project.StorageIDLabel] = id
	labels[project.ExchangeGenerationLabel] = "1"
	podMeta["labels"] = labels
	podSpec := mapOf(spec, "spec")
	podSpec["volumes"] = []any{map[string]any{"name": "exchange", "persistentVolumeClaim": map[string]any{"claimName": "exchange-" + id}}}
	container := mapOf(podSpec, "containers")
	_ = container
	// Use the parsed Deployment labels/spec from the object above.
	w, err := Parse("Deployment", obj)
	if err != nil {
		t.Fatal(err)
	}
	w.PodSpec.Containers[0].VolumeMounts = []VolumeMount{{Name: "exchange", MountPath: "/data", SubPath: "files", ReadOnly: false}}
	info := namespaceInfo{Owner: testOwner, ExchangeStorageID: id, ExchangeClaim: "exchange-" + id, ExchangePhase: "ready", ExchangeGeneration: 1, ExchangeUID: 31011}
	h := &Handler{ExchangePublisherNamespace: "lab-publisher", ExchangePublisherServiceAccount: "exchange"}
	req := &admissionRequest{Kind: groupVersionKind{Kind: "Deployment"}, Namespace: testNamespace, Operation: "CREATE", UserInfo: userInfo{Username: "system:serviceaccount:lab-publisher:exchange"}}
	if resp := h.reviewExchangeDAV(context.Background(), req, &admissionResponse{Allowed: true}, w, info, "exchange-publisher"); !resp.Allowed {
		t.Fatalf("trusted DAV rejected: %+v", resp.Status)
	}
	w.PodSpec.Containers[0].VolumeMounts = []VolumeMount{{Name: "exchange", MountPath: "/data", ReadOnly: false}}
	if resp := h.reviewExchangeDAV(context.Background(), req, &admissionResponse{Allowed: true}, w, info, "exchange-publisher"); resp.Allowed {
		t.Fatal("DAV missing subPath=files accepted")
	}
	w.PodSpec.Containers[0].VolumeMounts = []VolumeMount{{Name: "exchange", MountPath: "/data", SubPath: "files", ReadOnly: false}}
	if resp := h.reviewExchangeDAV(context.Background(), req, &admissionResponse{Allowed: true}, w, info, "provisioner"); resp.Allowed {
		t.Fatal("ordinary workspace caller created DAV")
	}
	info.ExchangePhase = "revoked"
	if resp := h.reviewExchangeDAV(context.Background(), req, &admissionResponse{Allowed: true}, w, info, "exchange-publisher"); resp.Allowed {
		t.Fatal("revoked DAV accepted")
	}
}

func TestR50ExchangeVolumePublisherScope(t *testing.T) {
	obj := map[string]any{"apiVersion": "v1", "kind": "PersistentVolumeClaim",
		"metadata": map[string]any{"name": "exchange-" + "11111111111111111111111111111111", "namespace": testNamespace, "labels": map[string]any{project.OwnerIDLabel: testOwner}},
		"spec":     map[string]any{"storageClassName": project.ExchangeStorageClass, "accessModes": []any{"ReadWriteMany"}}}
	raw, _ := json.Marshal(obj)
	req := &admissionRequest{Kind: groupVersionKind{Kind: "PersistentVolumeClaim"}, Namespace: testNamespace, Operation: "CREATE", Object: raw,
		UserInfo: userInfo{Username: "system:serviceaccount:lab-publisher:exchange"}}
	h, server := newHandler(t, &fakeProvider{})
	defer server.Close()
	h.ExchangePublisherNamespace, h.ExchangePublisherServiceAccount = "lab-publisher", "exchange"
	if resp := h.reviewExchangeVolume(context.Background(), req, &admissionResponse{Allowed: true}); !resp.Allowed {
		t.Fatalf("publisher claim rejected: %+v", resp.Status)
	}
	req.UserInfo = userInfo{Username: provisioner}
	if resp := h.reviewExchangeVolume(context.Background(), req, &admissionResponse{Allowed: true}); resp.Allowed {
		t.Fatal("ordinary workspace created exchange PVC")
	}
}

func TestR50ExchangeRequiresOneMainContainerMount(t *testing.T) {
	labels := map[string]any{project.StorageIDLabel: "11111111111111111111111111111111", project.ExchangeGenerationLabel: "1"}
	if v := exchangeViolations(r50Workload(t, "ready", "/exchange", false, labels), r50Constraints("ready")); len(v) != 0 {
		t.Fatalf("fixture invalid: %v", v)
	}
	noMount := r50Workload(t, "ready", "/exchange", false, labels)
	noMount.PodSpec.Containers[0].VolumeMounts = nil
	if len(exchangeViolations(noMount, r50Constraints("ready"))) == 0 {
		t.Fatal("declared volume without mount accepted")
	}
	initOnly := r50Workload(t, "ready", "/exchange", false, labels)
	initOnly.PodSpec.InitContainers = []Container{{Name: "init", VolumeMounts: []VolumeMount{{Name: "exchange", MountPath: "/exchange"}}}}
	initOnly.PodSpec.Containers[0].VolumeMounts = nil
	if len(exchangeViolations(initOnly, r50Constraints("ready"))) == 0 {
		t.Fatal("init-only mount accepted")
	}
	duplicate := r50Workload(t, "ready", "/exchange", false, labels)
	duplicate.PodSpec.Containers[0].VolumeMounts = append(duplicate.PodSpec.Containers[0].VolumeMounts, VolumeMount{Name: "exchange", MountPath: "/exchange", SubPath: "files"})
	if len(exchangeViolations(duplicate, r50Constraints("ready"))) == 0 {
		t.Fatal("duplicate mount accepted")
	}
	for name, mutate := range map[string]func(*Workload){
		"empty-subpath": func(w *Workload) { w.PodSpec.Containers[0].VolumeMounts[0].SubPath = "" },
		"wrong-subpath": func(w *Workload) { w.PodSpec.Containers[0].VolumeMounts[0].SubPath = "other" },
		"subpath-expr":  func(w *Workload) { w.PodSpec.Containers[0].VolumeMounts[0].SubPathExpr = "files" },
		"local-replace": func(w *Workload) {
			w.PodSpec.Volumes = append(w.PodSpec.Volumes, map[string]any{"name": "local", "emptyDir": map[string]any{}})
			w.PodSpec.Containers[0].VolumeMounts = append(w.PodSpec.Containers[0].VolumeMounts, VolumeMount{Name: "local", MountPath: "/exchange"})
		},
	} {
		w := r50Workload(t, "ready", "/exchange", false, labels)
		mutate(w)
		if len(exchangeViolations(w, r50Constraints("ready"))) == 0 {
			t.Errorf("%s accepted", name)
		}
	}
}
