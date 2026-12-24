package controller

import (
	"context"
	"encoding/json"
	"strings"
	"testing"

	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

func davChainFixture(t *testing.T) (map[string]any, map[string]any, map[string]any) {
	t.Helper()
	id := strings.Repeat("1", 32)
	claim := "exchange-" + id
	image := "lab.local/lab-exchange-dav@sha256:" + strings.Repeat("b", 64)
	uid := int64(31011)
	labels := map[string]any{project.DAVAppLabel: project.DAVAppValue, project.StorageIDLabel: id, project.ExchangeGenerationLabel: "1"}
	spec := map[string]any{
		"automountServiceAccountToken": false, "enableServiceLinks": false,
		"nodeSelector":    map[string]any{"lab.example/role": "compute"},
		"securityContext": map[string]any{"runAsNonRoot": true, "runAsUser": uid, "runAsGroup": uid, "fsGroup": uid},
		"containers": []any{map[string]any{
			"name": "dav", "image": image,
			"args": []any{"--listen=:8443", "--data-dir=/data", "--auth-file=/run/exchange/auth/auth.json",
				"--tls-cert=/run/exchange/tls/tls.crt", "--tls-key=/run/exchange/tls/tls.key",
				"--expected-uid=31011", "--expected-fstype=nfs4", "--expected-source=pvc-00000000-0000-0000-0000-000000000065"},
			"securityContext": map[string]any{"runAsNonRoot": true, "runAsUser": uid, "runAsGroup": uid,
				"allowPrivilegeEscalation": false, "readOnlyRootFilesystem": true},
			"resources": map[string]any{"requests": map[string]any{"cpu": "100m", "memory": "128Mi", "ephemeral-storage": "64Mi"},
				"limits": map[string]any{"cpu": "250m", "memory": "256Mi", "ephemeral-storage": "128Mi"}},
			"volumeMounts": []any{
				map[string]any{"name": "exchange", "mountPath": "/data", "subPath": "files"},
				map[string]any{"name": "auth", "mountPath": "/run/exchange/auth", "readOnly": true},
				map[string]any{"name": "tls", "mountPath": "/run/exchange/tls", "readOnly": true},
			},
		}},
		"volumes": []any{
			map[string]any{"name": "exchange", "persistentVolumeClaim": map[string]any{"claimName": claim}},
			map[string]any{"name": "auth", "secret": map[string]any{"secretName": "exchange-dav-auth-" + id}},
			map[string]any{"name": "tls", "secret": map[string]any{"secretName": "exchange-dav-tls-" + id}},
		},
	}
	depName := "exchange-dav-" + id
	depUID := "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
	template := map[string]any{"metadata": map[string]any{"labels": labels}, "spec": spec}
	dep := map[string]any{
		"apiVersion": "apps/v1", "kind": "Deployment",
		"metadata": map[string]any{"name": depName, "namespace": testNS, "uid": depUID, "labels": labels},
		"spec":     map[string]any{"replicas": 1, "strategy": map[string]any{"type": "Recreate"}, "template": template},
	}
	rsName := depName + "-abc"
	rsUID := "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"
	rs := map[string]any{
		"apiVersion": "apps/v1", "kind": "ReplicaSet",
		"metadata": map[string]any{"name": rsName, "namespace": testNS, "uid": rsUID, "labels": labels,
			"ownerReferences": []any{map[string]any{"apiVersion": "apps/v1", "kind": "Deployment", "name": depName, "uid": depUID, "controller": true}}},
		"spec": map[string]any{"replicas": 1, "template": template},
	}
	pod := map[string]any{
		"apiVersion": "v1", "kind": "Pod",
		"metadata": map[string]any{"name": rsName + "-pod", "namespace": testNS, "uid": "ffffffff-ffff-4fff-8fff-ffffffffffff", "labels": labels,
			"ownerReferences": []any{map[string]any{"apiVersion": "apps/v1", "kind": "ReplicaSet", "name": rsName, "uid": rsUID, "controller": true}}},
		"spec": spec,
	}
	return davClone(dep), davClone(rs), davClone(pod)
}

func TestDAVBurstLimits(t *testing.T) {
	_, _, pod := davChainFixture(t)
	container := asSlice(davMap(pod["spec"])["containers"])[0].(map[string]any)
	limits := davMap(davMap(container["resources"])["limits"])
	for _, cpu := range []string{"250m", "1", "500m", "2", ""} {
		limits["cpu"] = cpu
		if davResourcesValid(container) != (cpu == "250m" || cpu == "1") {
			t.Errorf("incorrect DAV CPU limit handling %s", cpu)
		}
	}
}

func davClone(m map[string]any) map[string]any {
	b, _ := json.Marshal(m)
	var out map[string]any
	_ = json.Unmarshal(b, &out)
	return out
}

func davAPI(dep, rs, pod map[string]any) *fakeKube {
	return &fakeKube{applies: map[string]map[string]any{}, objects: map[string][]map[string]any{
		"/apis/apps/v1/deployments": {dep}, "/apis/apps/v1/replicasets": {rs},
	}, pods: []map[string]any{pod},
		getObjects: r50ExchangeObjects("exchange-"+strings.Repeat("1", 32), "00000000-0000-0000-0000-000000000065", "pvc-00000000-0000-0000-0000-000000000065")}
}

func TestR50TrustedDAVChainDoesNotBlockNeverCreatedRelease(t *testing.T) {
	dep, rs, pod := davChainFixture(t)
	api := davAPI(dep, rs, pod)
	p := &fakePolicy{state: r50ExchangeState("ready", "00000000-0000-0000-0000-000000000065", "pvc-00000000-0000-0000-0000-000000000065"), neverCreatedRelease: true}
	ctrl := newController(t, api, p)
	ctrl.ExchangeDAVImage = "lab.local/lab-exchange-dav@sha256:" + strings.Repeat("b", 64)
	ctx := context.Background()
	for i := 0; i < 2; i++ {
		if _, err := ctrl.Reconcile(ctx); err != nil {
			t.Fatal(err)
		}
	}
	if len(p.neverCreatedCalls) != 1 {
		t.Fatalf("trusted DAV chain blocked release: calls=%d", len(p.neverCreatedCalls))
	}
	if _, err := ctrl.Reconcile(ctx); err != nil {
		t.Fatal(err)
	}
	if len(p.neverCreatedCalls) != 1 {
		t.Fatalf("trusted DAV release was not exactly once: %d", len(p.neverCreatedCalls))
	}
}

func TestR50DAVChainForgeryOrRevocationStillBlocks(t *testing.T) {
	cases := map[string]func(*map[string]any, *map[string]any, *map[string]any, *policy.DesiredState){
		"zero-target-still-running": func(_ *map[string]any, rs *map[string]any, _ *map[string]any, _ *policy.DesiredState) {
			davMap((*rs)["spec"])["replicas"] = 0
			(*rs)["status"] = map[string]any{"replicas": 1}
		},
		"zero-target-with-pod": func(_ *map[string]any, rs *map[string]any, _ *map[string]any, _ *policy.DesiredState) {
			davMap((*rs)["spec"])["replicas"] = 0
			(*rs)["status"] = map[string]any{"replicas": 0}
		},
		"orphan-pod": func(_ *map[string]any, _ *map[string]any, pod *map[string]any, _ *policy.DesiredState) {
			delete((*pod)["metadata"].(map[string]any), "ownerReferences")
		},
		"wrong-rs-owner": func(_ *map[string]any, rs *map[string]any, _ *map[string]any, _ *policy.DesiredState) {
			(*rs)["metadata"].(map[string]any)["ownerReferences"].([]any)[0].(map[string]any)["uid"] = "00000000-0000-0000-0000-000000000099"
		},
		"wrong-image": func(dep *map[string]any, _ *map[string]any, _ *map[string]any, _ *policy.DesiredState) {
			(*dep)["spec"].(map[string]any)["template"].(map[string]any)["spec"].(map[string]any)["containers"].([]any)[0].(map[string]any)["image"] = "evil/image@sha256:" + strings.Repeat("c", 64)
		},
		"missing-generation": func(_ *map[string]any, _ *map[string]any, pod *map[string]any, _ *policy.DesiredState) {
			delete((*pod)["metadata"].(map[string]any)["labels"].(map[string]any), project.ExchangeGenerationLabel)
		},
		"revoked-binding": func(_ *map[string]any, _ *map[string]any, _ *map[string]any, st *policy.DesiredState) {
			st.Users[0].Exchange.Phase = "revoked"
		},
	}
	for name, mutate := range cases {
		t.Run(name, func(t *testing.T) {
			dep, rs, pod := davChainFixture(t)
			st := r50ExchangeState("ready", "00000000-0000-0000-0000-000000000065", "pvc-00000000-0000-0000-0000-000000000065")
			mutate(&dep, &rs, &pod, &st)
			api := davAPI(dep, rs, pod)
			p := &fakePolicy{state: st, neverCreatedRelease: true}
			ctrl := newController(t, api, p)
			ctrl.ExchangeDAVImage = "lab.local/lab-exchange-dav@sha256:" + strings.Repeat("b", 64)
			for i := 0; i < 3; i++ {
				if _, err := ctrl.Reconcile(context.Background()); err != nil {
					t.Fatal(err)
				}
			}
			if len(p.neverCreatedCalls) != 0 {
				t.Fatalf("forged/revoked DAV chain was excluded: %v", p.neverCreatedCalls)
			}
		})
	}
}

func TestR50DAVExclusionRequiresConfiguredImage(t *testing.T) {
	dep, rs, pod := davChainFixture(t)
	api := davAPI(dep, rs, pod)
	p := &fakePolicy{state: r50ExchangeState("ready", "00000000-0000-0000-0000-000000000065", "pvc-00000000-0000-0000-0000-000000000065"), neverCreatedRelease: true}
	ctrl := newController(t, api, p) // no ExchangeDAVImage: legacy behavior preserved
	for i := 0; i < 3; i++ {
		if _, err := ctrl.Reconcile(context.Background()); err != nil {
			t.Fatal(err)
		}
	}
	if len(p.neverCreatedCalls) != 0 {
		t.Fatal("DAV chain excluded without a trusted DAV image")
	}
}

func TestR50ScheduledDAVPodIsTrustedButControllerNodeIsNot(t *testing.T) {
	// The real scheduler adds nodeName only to the Pod; the controller
	// templates must remain free of a pre-selected node.
	for _, tc := range []struct {
		name                string
		scheduled, template bool
		want                int
	}{
		{"scheduled", true, false, 1},
		{"template-node", false, true, 0},
	} {
		t.Run(tc.name, func(t *testing.T) {
			dep, rs, pod := davChainFixture(t)
			if tc.scheduled {
				pod["spec"].(map[string]any)["nodeName"] = "lab-t4-01"
			}
			if tc.template {
				dep["spec"].(map[string]any)["template"].(map[string]any)["spec"].(map[string]any)["nodeName"] = "lab-t4-01"
			}
			p := &fakePolicy{state: r50ExchangeState("ready", "00000000-0000-0000-0000-000000000065", "pvc-00000000-0000-0000-0000-000000000065"), neverCreatedRelease: true}
			ctrl := newController(t, davAPI(dep, rs, pod), p)
			ctrl.ExchangeDAVImage = "lab.local/lab-exchange-dav@sha256:" + strings.Repeat("b", 64)
			for i := 0; i < 3; i++ {
				if _, err := ctrl.Reconcile(context.Background()); err != nil {
					t.Fatal(err)
				}
			}
			if len(p.neverCreatedCalls) != tc.want {
				t.Fatalf("release calls=%d want=%d", len(p.neverCreatedCalls), tc.want)
			}
		})
	}
}

func TestR50DAVExtraContainersAreRejected(t *testing.T) {
	for _, field := range []string{"initContainers", "ephemeralContainers"} {
		t.Run(field, func(t *testing.T) {
			dep, rs, pod := davChainFixture(t)
			pod["spec"].(map[string]any)[field] = []any{map[string]any{"name": "other", "image": "other:1"}}
			p := &fakePolicy{state: r50ExchangeState("ready", "00000000-0000-0000-0000-000000000065", "pvc-00000000-0000-0000-0000-000000000065"), neverCreatedRelease: true}
			ctrl := newController(t, davAPI(dep, rs, pod), p)
			ctrl.ExchangeDAVImage = "lab.local/lab-exchange-dav@sha256:" + strings.Repeat("b", 64)
			for i := 0; i < 3; i++ {
				if _, err := ctrl.Reconcile(context.Background()); err != nil {
					t.Fatal(err)
				}
			}
			if len(p.neverCreatedCalls) != 0 {
				t.Fatal("extra container was trusted")
			}
		})
	}
}

func TestR50ScheduledDAVChainAllowsNormalWorkspaceStopRelease(t *testing.T) {
	dep, rs, davPod := davChainFixture(t)
	davPod["spec"].(map[string]any)["nodeName"] = "lab-t4-01"
	workspacePod := map[string]any{
		"metadata": map[string]any{"name": "ws-a", "namespace": testNS, "uid": testUID,
			"labels": map[string]any{project.WorkspaceIDLabel: testWS,
				"lab.example/build-id":       "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
				"lab.example/reservation-id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
				"lab.example/spec-revision":  "1"}},
		"spec":   map[string]any{"containers": []any{map[string]any{"name": "dev"}}},
		"status": map[string]any{"phase": "Running"},
	}
	api := davAPI(dep, rs, davPod)
	// A normal Recreate rollout retains the old DAV ReplicaSet for rollback.
	history := davClone(rs)
	meta := davMap(history["metadata"])
	meta["uid"], meta["name"] = "00000000-0000-0000-0000-000000000099", "previous-dav"
	davMap(history["spec"])["replicas"] = 0
	history["status"] = map[string]any{"replicas": 0}
	path := "/apis/apps/v1/replicasets"
	api.objects[path] = append(api.objects[path], history)
	api.pods = append(api.pods, workspacePod)
	p := &fakePolicy{state: r50ExchangeState("ready", "00000000-0000-0000-0000-000000000065", "pvc-00000000-0000-0000-0000-000000000065")}
	ctrl := newController(t, api, p)
	ctrl.ExchangeDAVImage = "lab.local/lab-exchange-dav@sha256:" + strings.Repeat("b", 64)
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	api.pods = []map[string]any{davPod}
	for i := 0; i < 2; i++ {
		if _, err := ctrl.Reconcile(context.Background()); err != nil {
			t.Fatal(err)
		}
	}
	if len(p.releases) != 1 || p.releases[0] != testWS {
		t.Fatalf("normal stop release=%v; DAV chain should not block it", p.releases)
	}
	if len(p.neverCreatedCalls) != 0 {
		t.Fatalf("normal stop used never-created release: %v", p.neverCreatedCalls)
	}
}
