package admission

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"testing"

	"lab.example.org/lab-runtime/internal/homegrace"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

func TestHomeGraceAdmission(t *testing.T) {
	type object = map[string]any
	const owner = "11111111-1111-4111-8111-111111111111"
	const runtime = "system:serviceaccount:lab-runtime-system:lab-runtime"
	raw, err := os.ReadFile("../homegrace/testdata/defaulted.json")
	if err != nil {
		t.Fatal(err)
	}
	p, _ := decodeAdmissionObject(raw)
	b, ok := homegrace.Match(p, owner, false)
	if !ok {
		t.Fatal("fixture")
	}
	ns, claim := policy.NamespaceFor(owner), policy.HomeClaimFor(owner)
	type trial struct {
		caller, op, change string
		want               bool
	}
	for _, tc := range []trial{
		{runtime, "CREATE", "ok", true},
		{runtime, "UPDATE", "immutable", false},
		{"system:serviceaccount:lab-coder-official:coder", "CREATE", "provisioner", false},
		{"system:serviceaccount:kube-system:replicaset-controller", "CREATE", "controller", false},
		{runtime, "CREATE", "disabled", false}, {runtime, "CREATE", "suspended", false},
		{runtime, "CREATE", "oldUID", false}, {runtime, "CREATE", "notReady", false},
		{runtime, "CREATE", "oldPVC", false}, {runtime, "CREATE", "crossOwner", false},
		{runtime, "CREATE", "notRWX", false}, {runtime, "CREATE", "terminating", false},
		{runtime, "CREATE", "missing", false}, {runtime, "CREATE", "edited", false},
	} {
		t.Run(tc.change, func(t *testing.T) {
			meta := object{"name": b.Parent, "namespace": ns, "uid": b.UID, "labels": object{
				"app": "coder-workspace", project.WorkspaceIDLabel: "22222222-2222-4222-8222-222222222222",
				project.ManagedByLabel: project.ManagedByValue, project.OwnerIDLabel: owner, "lab.example/coder-owner": owner,
				"lab.example/build-id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "lab.example/reservation-id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
				"lab.example/spec-revision": "1"}}
			parent := object{"metadata": meta, "spec": object{"nodeName": b.Node, "nodeSelector": object{"lab.example/role": "compute"},
				"volumes": []any{object{"name": "home", "persistentVolumeClaim": object{"claimName": claim}}}},
				"status": object{"phase": "Running", "conditions": []any{object{"type": "Ready", "status": "True"}}}}
			labels := object{project.ManagedByLabel: project.ManagedByValue, project.OwnerIDLabel: owner, "lab.example/home-backend": "longhorn"}
			pvc := object{"metadata": object{"name": claim, "namespace": ns, "uid": b.PVCUID, "labels": labels},
				"spec":   object{"storageClassName": "lab-home-longhorn", "volumeName": "pvc-" + b.PVCUID, "accessModes": []any{"ReadWriteMany"}},
				"status": object{"phase": "Bound"}}
			nsLabels := object{project.ManagedByLabel: project.ManagedByValue, project.OwnerIDLabel: owner}
			nsMeta := object{"name": ns, "labels": nsLabels, "annotations": object{project.HomeClaimAnno: claim, project.HomeReadyAnno: "true"}}
			owners := []string{owner}
			body := raw
			switch tc.change {
			case "disabled":
				owners = nil
			case "suspended":
				nsLabels[project.SuspendedLabel] = "true"
			case "oldUID":
				meta["uid"] = owner
			case "notReady":
				parent["status"] = object{"phase": "Pending"}
			case "oldPVC":
				mapOf(pvc, "metadata")["uid"] = owner
			case "crossOwner":
				labels[project.OwnerIDLabel] = b.UID
			case "notRWX":
				mapOf(pvc, "spec")["accessModes"] = []any{"ReadWriteOnce"}
			case "terminating":
				meta["deletionTimestamp"] = "now"
			case "edited":
				other, _ := decodeAdmissionObject(raw)
				mapOf(other, "spec")["hostPID"] = true
				body, _ = json.Marshal(other)
			}
			root := "/api/v1/namespaces/" + ns
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if r.Method != "GET" {
					t.Error("write during admission")
					http.NotFound(w, r)
					return
				}
				switch r.URL.Path {
				case root:
					json.NewEncoder(w).Encode(object{"metadata": nsMeta})
				case root + "/pods/" + b.Parent:
					if tc.change == "missing" {
						http.NotFound(w, r)
						return
					}
					json.NewEncoder(w).Encode(parent)
				case root + "/persistentvolumeclaims/" + claim:
					json.NewEncoder(w).Encode(pvc)
				default:
					http.NotFound(w, r)
				}
			}))
			defer server.Close()
			client, err := kube.New(server.URL, "", nil)
			if err != nil {
				t.Fatal(err)
			}
			h := Handler{Namespace: "lab-runtime-system", ServiceAccount: "lab-runtime", ProvisionerNamespace: "lab-coder-official",
				ProvisionerServiceAccount: "coder", Client: client, HomeGraceOwners: owners}
			req := &admissionRequest{Kind: groupVersionKind{Version: "v1", Kind: "Pod"}, Resource: groupVersionResource{Version: "v1", Resource: "pods"},
				Namespace: ns, Name: homegrace.Name, Operation: tc.op, Object: body, UserInfo: userInfo{Username: tc.caller}}
			if r := h.Review(context.Background(), req); r.Allowed != tc.want {
				t.Fatalf("got %+v, want %v", r.Status, tc.want)
			}
		})
	}
}
