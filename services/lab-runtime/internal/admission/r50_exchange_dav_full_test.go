package admission

import (
	"context"
	"strings"
	"testing"

	"lab.example.org/lab-runtime/internal/project"
)

func standardDAVDeployment(t *testing.T) (map[string]any, *Handler) {
	t.Helper()
	id := "11111111111111111111111111111111"
	image := "lab.local/lab-exchange-dav@sha256:" + strings.Repeat("b", 64)
	obj := deploymentObject()
	meta := mapOf(obj, "metadata")
	meta["name"] = "exchange-dav-" + id
	spec := mapOf(mapOf(obj, "spec"), "template")
	podMeta := mapOf(spec, "metadata")
	labels := mapOf(podMeta, "labels")
	labels[project.DAVAppLabel] = project.DAVAppValue
	labels[project.StorageIDLabel] = id
	labels[project.ExchangeGenerationLabel] = "1"
	podSpec := mapOf(spec, "spec")
	podSpec["automountServiceAccountToken"] = false
	podSpec["enableServiceLinks"] = false
	podSpec["securityContext"] = map[string]any{"runAsNonRoot": true, "runAsUser": 31011, "runAsGroup": 31011, "fsGroup": 31011, "seccompProfile": map[string]any{"type": "RuntimeDefault"}}
	podSpec["volumes"] = []any{
		map[string]any{"name": "exchange", "persistentVolumeClaim": map[string]any{"claimName": "exchange-" + id}},
		map[string]any{"name": "auth", "secret": map[string]any{"secretName": "exchange-dav-auth-" + id}},
		map[string]any{"name": "tls", "secret": map[string]any{"secretName": "exchange-dav-tls-" + id}},
	}
	container := mapOf(podSpec, "containers")
	_ = container
	c := podSpec["containers"].([]any)[0].(map[string]any)
	c["name"] = "dav"
	c["image"] = image
	c["args"] = []any{"--listen=:8443", "--data-dir=/data", "--auth-file=/run/exchange/auth/auth.json", "--tls-cert=/run/exchange/tls/tls.crt", "--tls-key=/run/exchange/tls/tls.key", "--expected-uid=31011", "--expected-fstype=nfs4", "--expected-source=pvc-00000000-0000-0000-0000-000000000065"}
	c["resources"] = map[string]any{"requests": map[string]any{"cpu": "100m", "memory": "128Mi", "ephemeral-storage": "64Mi"}, "limits": map[string]any{"cpu": "250m", "memory": "256Mi", "ephemeral-storage": "128Mi"}}
	c["securityContext"] = map[string]any{"runAsNonRoot": true, "runAsUser": 31011, "runAsGroup": 31011, "allowPrivilegeEscalation": false, "readOnlyRootFilesystem": true, "capabilities": map[string]any{"drop": []any{"ALL"}}}
	c["volumeMounts"] = []any{
		map[string]any{"name": "exchange", "mountPath": "/data", "subPath": "files"},
		map[string]any{"name": "auth", "mountPath": "/run/exchange/auth", "readOnly": true},
		map[string]any{"name": "tls", "mountPath": "/run/exchange/tls", "readOnly": true},
	}
	h := &Handler{ExchangePublisherNamespace: "lab-publisher", ExchangePublisherServiceAccount: "exchange",
		ExchangeDAVPublisherNamespace: "lab-publisher", ExchangeDAVPublisherServiceAccount: "exchange-dav", ExchangeDAVImage: image}
	return obj, h
}

func TestR50DAVFullTemplateAndImageChecks(t *testing.T) {
	obj, h := standardDAVDeployment(t)
	id := strings.Repeat("1", 32)
	image := h.ExchangeDAVImage
	w, err := Parse("Deployment", obj)
	if err != nil {
		t.Fatal(err)
	}
	info := namespaceInfo{Owner: testOwner, ExchangeStorageID: id, ExchangeClaim: "exchange-" + id, ExchangePhase: "ready", ExchangeGeneration: 1, ExchangeUID: 31011,
		ExchangePVCUID: "00000000-0000-0000-0000-000000000065", ExchangeVolumeHandle: "pvc-00000000-0000-0000-0000-000000000065"}
	req := &admissionRequest{Kind: groupVersionKind{Kind: "Deployment"}, Namespace: testNamespace, Operation: "CREATE", UserInfo: userInfo{Username: "system:serviceaccount:lab-publisher:exchange-dav"}}
	if resp := h.reviewExchangeDAV(context.Background(), req, &admissionResponse{Allowed: true}, w, info, "exchange-dav-publisher"); !resp.Allowed {
		t.Fatalf("full DAV rejected: %+v", resp.Status)
	}
	// W4 omits container UID/GID and inherits the pod binding; that must be accepted.
	w.PodSpec.Containers[0].SecurityContext.RunAsUser = nil
	w.PodSpec.Containers[0].SecurityContext.RunAsGroup = nil
	if resp := h.reviewExchangeDAV(context.Background(), req, &admissionResponse{Allowed: true}, w, info, "exchange-dav-publisher"); !resp.Allowed {
		t.Fatalf("inherited DAV identity rejected: %+v", resp.Status)
	}
	conflict := int64(31012)
	w.PodSpec.Containers[0].SecurityContext.RunAsUser = &conflict
	if resp := h.reviewExchangeDAV(context.Background(), req, &admissionResponse{Allowed: true}, w, info, "exchange-dav-publisher"); resp.Allowed {
		t.Fatal("DAV explicit identity conflict accepted")
	}
	w.PodSpec.Containers[0].SecurityContext.RunAsUser = nil
	h.ExchangeDAVImage = image
	for _, cpu := range []string{"1", "1000m", "500m", "2"} {
		w.PodSpec.Containers[0].Resources.Limits["cpu"] = cpu
		resp := h.reviewExchangeDAV(context.Background(), req, &admissionResponse{Allowed: true}, w, info, "exchange-dav-publisher")
		if resp.Allowed != (cpu == "1" || cpu == "1000m") || bootstrapResourcesOK(w.PodSpec.Containers[0]) {
			t.Fatalf("incorrect DAV/initializer CPU limit handling %s", cpu)
		}
	}
	for name, resources := range map[string]ResourceRequirements{
		"below-limitrange": {Requests: map[string]string{"cpu": "50m", "memory": "64Mi", "ephemeral-storage": "64Mi"},
			Limits: map[string]string{"cpu": "250m", "memory": "256Mi", "ephemeral-storage": "128Mi"}},
		"above-contract": {Requests: map[string]string{"cpu": "100m", "memory": "128Mi", "ephemeral-storage": "64Mi"},
			Limits: map[string]string{"cpu": "500m", "memory": "512Mi", "ephemeral-storage": "256Mi"}},
	} {
		w.PodSpec.Containers[0].Resources = resources
		if resp := h.reviewExchangeDAV(context.Background(), req, &admissionResponse{Allowed: true}, w, info, "exchange-dav-publisher"); resp.Allowed {
			t.Fatalf("DAV %s resources accepted", name)
		}
	}
	w.PodSpec.Containers[0].Resources = ResourceRequirements{Requests: map[string]string{"cpu": "100m", "memory": "128Mi", "ephemeral-storage": "64Mi"},
		Limits: map[string]string{"cpu": "250m", "memory": "256Mi", "ephemeral-storage": "128Mi"}}
	h.ExchangeDAVImage = ""
	if resp := h.reviewExchangeDAV(context.Background(), req, &admissionResponse{Allowed: true}, w, info, "exchange-dav-publisher"); resp.Allowed {
		t.Fatal("DAV unconfigured image accepted")
	}
	h.ExchangeDAVImage = image
	// required checks for image and command replacement
	w.PodSpec.Containers[0].Image = "other/image@sha256:" + strings.Repeat("b", 64)
	if resp := h.reviewExchangeDAV(context.Background(), req, &admissionResponse{Allowed: true}, w, info, "exchange-dav-publisher"); resp.Allowed {
		t.Fatal("replaced DAV image accepted")
	}
	w.PodSpec.Containers[0].Image = image
	w.PodSpec.Containers[0].Command = []string{"/bin/sh"}
	if resp := h.reviewExchangeDAV(context.Background(), req, &admissionResponse{Allowed: true}, w, info, "exchange-dav-publisher"); resp.Allowed {
		t.Fatal("DAV command override accepted")
	}
}
