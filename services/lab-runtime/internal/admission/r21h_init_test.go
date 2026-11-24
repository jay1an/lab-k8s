package admission

import (
	"context"
	"testing"

	"lab.example.org/lab-runtime/internal/project"
)

const runtimeSA = "system:serviceaccount:lab-runtime-system:lab-runtime"

func initPod(image, pvcUID string) map[string]any {
	uid, gid := int64(10001), int64(10001)
	labels := map[string]any{
		project.OwnerIDLabel: testOwner, "lab.example/home-init": "true",
		"lab.example/home-claim": "home-alice", "lab.example/pvc-uid": pvcUID,
		"lab.example/home-uid": "10001", "lab.example/home-gid": "10001",
	}
	sc := map[string]any{"runAsNonRoot": true, "runAsUser": uid, "runAsGroup": gid,
		"allowPrivilegeEscalation": false, "privileged": false, "readOnlyRootFilesystem": true,
		"capabilities":   map[string]any{"drop": []any{"ALL"}},
		"seccompProfile": map[string]any{"type": "RuntimeDefault"}}
	return map[string]any{
		"apiVersion": "v1", "kind": "Pod",
		"metadata": map[string]any{"name": "home-init-x", "namespace": testNamespace, "labels": labels},
		"spec": map[string]any{
			"restartPolicy": "Never", "automountServiceAccountToken": false,
			"nodeSelector": map[string]any{"lab.example/role": "compute"},
			"securityContext": map[string]any{"runAsNonRoot": true, "runAsUser": uid, "runAsGroup": gid,
				"fsGroup": gid, "seccompProfile": map[string]any{"type": "RuntimeDefault"}},
			"containers": []any{map[string]any{"name": "init-check", "image": image,
				"securityContext": sc,
				"resources": map[string]any{"requests": map[string]any{"cpu": "10m", "memory": "16Mi"},
					"limits": map[string]any{"cpu": "50m", "memory": "64Mi"}},
				"volumeMounts": []any{map[string]any{"name": "home", "mountPath": "/home"}}}},
			"volumes": []any{map[string]any{"name": "home", "persistentVolumeClaim": map[string]any{"claimName": "home-alice"}}},
		},
	}
}

func TestHomeInitAdmissionRuntimeOnly(t *testing.T) {
	handler, server := newHandler(t, &fakeProvider{})
	defer server.Close()
	handler.HomeInitImage = "lab.local/home-init@sha256:0000000000000000000000000000000000000000000000000000000000000000"
	resp := handler.Review(context.Background(), requestFor("Pod", initPod(handler.HomeInitImage, "pvc-current"), runtimeSA))
	if !resp.Allowed {
		t.Fatalf("controlled init Pod was denied: %+v", resp.Status)
	}
	if resp.AuditAnnotations["lab.example/pvc-uid"] != "pvc-current" {
		t.Fatalf("init audit = %+v", resp.AuditAnnotations)
	}
	for name, tc := range map[string]struct {
		user  string
		image string
		pvc   string
	}{
		"provisioner": {provisioner, handler.HomeInitImage, "pvc-current"},
		"wrong_image": {runtimeSA, "other/image:latest", "pvc-current"},
		"stale_pvc":   {runtimeSA, handler.HomeInitImage, "pvc-old"},
	} {
		if response := handler.Review(context.Background(), requestFor("Pod", initPod(tc.image, tc.pvc), tc.user)); response.Allowed {
			t.Fatalf("%s init Pod was allowed", name)
		}
	}
}
