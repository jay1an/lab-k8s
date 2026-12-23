package homegrace

import (
	"encoding/json"
	"os"
	"testing"

	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

const owner = "11111111-1111-4111-8111-111111111111"

func fixture(t *testing.T) object {
	t.Helper()
	b, err := os.ReadFile("testdata/defaulted.json")
	if err != nil {
		t.Fatal(err)
	}
	p := object{}
	if err := json.Unmarshal(b, &p); err != nil {
		t.Fatal(err)
	}
	return p
}
func TestExactPod(t *testing.T) {
	p := fixture(t)
	b, ok := Match(p, owner, false)
	if !ok || b.Pod() == nil {
		t.Fatal("defaulted admission did not match")
	}
	bad := func(tag string, p object) {
		t.Helper()
		if _, ok := Match(p, owner, false); ok {
			t.Fatal("accepted " + tag)
		}
		obj(p, "metadata")["uid"] = "44444444-4444-4444-8444-444444444444"
		if _, ok := Match(p, owner, true); ok {
			t.Fatal("ignored " + tag)
		}
	}
	for key, value := range (object{
		"hostNetwork": true, "initContainers": []any{object{}}, "ephemeralContainers": []any{object{}},
		"serviceAccountName": "other", "automountServiceAccountToken": true,
		"priorityClassName": "system-node-critical", "activeDeadlineSeconds": float64(999999),
		"volumes": []any{object{"name": "home", "hostPath": object{"path": "/"}}}, "nodeName": "lab-control-01",
	}) {
		p := fixture(t)
		obj(p, "spec")[key] = value
		bad(key, p)
	}
	for key, value := range (object{
		"command": []any{"/bin/sh"}, "args": []any{"1"}, "image": "other", "env": []any{object{}},
		"volumeMounts": []any{object{"name": "home", "mountPath": "/home"}}, "volumeDevices": []any{object{}},
		"lifecycle":       object{"preStop": object{"sleep": object{"seconds": float64(200)}}},
		"securityContext": object{"privileged": true}, "resources": object{"limits": object{"nvidia.com/gpu": "1"}},
	}) {
		p := fixture(t)
		list(obj(p, "spec"), "containers")[0].(object)[key] = value
		bad(key, p)
	}
	for _, change := range []func(object){
		func(m object) { m["namespace"] = "foreign" },
		func(m object) { m["finalizers"] = []any{"x"} },
		func(m object) { obj(m, "labels")[project.WorkspaceIDLabel] = owner },
		func(m object) { m["annotations"] = object{"unexpected": "true"} },
		func(m object) { list(m, "ownerReferences")[0].(object)["blockOwnerDeletion"] = true },
	} {
		p := fixture(t)
		change(obj(p, "metadata"))
		bad("metadata drift", p)
	}
	spec := obj(p, "spec")
	spec["nodeName"] = "lab-t4-01"
	if _, ok := Match(p, owner, false); ok {
		t.Fatal("admission allowed assigned node")
	}
	delete(p, "kind")
	delete(p, "apiVersion")
	m := obj(p, "metadata")
	m["uid"] = "44444444-4444-4444-8444-444444444444"
	m["annotations"] = object{"cni.projectcalico.org/podIP": "192.0.2.1/32"}
	m["deletionTimestamp"] = "2026-12-23T12:00:00Z"
	if _, ok := Match(p, owner, true); !ok {
		t.Fatal("ignored normal terminating Pod")
	}
	claim := obj(list(spec, "volumes")[0].(object), "persistentVolumeClaim")
	claim["readOnly"] = false
	bad("writeable reference", p)
	claim["readOnly"] = true
	claim["claimName"] = "another"
	bad("foreign reference", p)
}

func TestCurrentGenerationOnly(t *testing.T) {
	b, _ := Match(fixture(t), owner, false)
	w := policy.WorkspaceProjection{ID: "22222222-2222-4222-8222-222222222222", BuildID: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
		ReservationID: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", SpecRevision: 1}
	u := policy.User{UserID: owner, Namespace: policy.NamespaceFor(owner), Status: "active", Workspaces: []policy.WorkspaceProjection{w},
		Home: policy.HomeProjection{Ready: true, Initialized: true, BackendKind: "longhorn", CSIDriver: "driver.longhorn.io", StorageClass: "lab-home-longhorn",
			Claim: policy.HomeClaimFor(owner), Volume: "pvc-" + b.PVCUID}}
	labels := object{project.OwnerIDLabel: owner, project.ManagedByLabel: project.ManagedByValue, "lab.example/coder-owner": owner,
		project.WorkspaceIDLabel: w.ID, "lab.example/reservation-id": w.ReservationID, "lab.example/spec-revision": "1",
		"lab.example/build-id": w.BuildID, "app": "coder-workspace"}
	p := object{"metadata": object{"name": b.Parent, "uid": b.UID, "labels": labels, "namespace": u.Namespace},
		"spec": object{"nodeSelector": object{"lab.example/role": "compute"}, "nodeName": b.Node,
			"volumes": []any{object{"name": "home", "persistentVolumeClaim": object{"claimName": u.Home.Claim}}}},
		"status": object{"phase": "Running", "conditions": []any{object{"type": "Ready", "status": "True"}}}}
	if got, ok := Candidate(u, p); !ok || got != b {
		t.Fatal("missing candidate")
	}
	for _, change := range []func(*policy.User){
		func(u *policy.User) { u.Status = "suspended" }, func(u *policy.User) { u.Home.Ready = false }, func(u *policy.User) { u.Home.Initialized = false },
		func(u *policy.User) { u.Home.Volume = "changed" }, func(u *policy.User) { u.Home.Claim = "other" }, func(u *policy.User) { u.Workspaces = nil },
	} {
		v := u
		change(&v)
		if _, ok := Candidate(v, p); ok {
			t.Fatal("ineligible subject")
		}
	}
	for k, v := range labels {
		labels[k] = b.UID
		if _, ok := Candidate(u, p); ok {
			t.Fatal("accepted changed label", k)
		}
		labels[k] = v
	}
	obj(p, "metadata")["deletionTimestamp"] = "now"
	if _, ok := Candidate(u, p); ok {
		t.Fatal("starting grace during stop")
	}
}
