package admission

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"lab.example.org/lab-runtime/internal/davrelease"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

func TestHomeOnlyServiceAndController(t *testing.T) {
	type obj = map[string]any
	const owner = "11111111-1111-4111-8111-111111111111"
	const volume = "22222222-2222-4222-8222-222222222222"
	ns, claim := policy.NamespaceFor(owner), policy.HomeClaimFor(owner)
	b := davrelease.Projects{Claim: claim, UID: 200001, ID: strings.Repeat("1", 32), Handle: "pvc-" + volume}
	name := "exchange-dav-" + b.ID
	selector := obj{project.DAVAppLabel: project.DAVAppValue, project.StorageIDLabel: b.ID}
	labels := obj{project.DAVAppLabel: project.DAVAppValue, project.StorageIDLabel: b.ID, project.OwnerIDLabel: owner, project.ExchangeGenerationLabel: "1"}
	meta := func(name string) obj {
		return obj{"name": name, "uid": name + "-uid", "namespace": ns, "labels": labels}
	}
	child := func(kind, parent, name string) obj {
		m := meta(name)
		m["ownerReferences"] = []any{obj{"controller": true, "apiVersion": "apps/v1", "kind": kind, "name": parent, "uid": parent + "-uid"}}
		return m
	}
	for _, test := range []string{"deployment", "pod", "rs", "suspended", "wrong-owner", "corrupt-pvc", "old-uid", "old-handle", "legacy-active", "foreign-service", "wrong-secret", "untrusted", "other-home", "extra-container", "image", "wrong-installer", "credentials-env", "host", "replace-exec", "placement", "stale-parent", "orphan", "selector", "replicas"} {
		t.Run(test, func(t *testing.T) {
			info := namespaceInfo{Owner: owner, HomeReady: true, HomeClaim: claim, ProjectViewID: b.ID, ProjectUID: b.UID, ProjectHandle: b.Handle}
			pvc := obj{"metadata": obj{"name": claim, "namespace": ns, "uid": volume, "labels": obj{project.OwnerIDLabel: owner, "lab.example/home-backend": "longhorn"}},
				"spec": obj{"volumeName": b.Handle, "storageClassName": "lab-home-longhorn", "accessModes": []any{"ReadWriteMany"}}, "status": obj{"phase": "Bound"}}
			spec, err := b.Pod()
			if err != nil {
				t.Fatal(err)
			}
			app := spec["containers"].([]any)[0].(obj)
			templ := obj{"metadata": obj{"labels": labels}, "spec": spec}
			ds := obj{"strategy": obj{"type": "Recreate"}, "replicas": 1, "selector": obj{"matchLabels": selector}, "template": templ}
			dep := obj{"metadata": meta(name), "spec": ds}
			rs := obj{"metadata": child("Deployment", name, name+"-rs"), "spec": obj{"replicas": 1, "template": templ}}
			podSpec, _ := b.Pod()
			for k, v := range (obj{"serviceAccountName": "default", "serviceAccount": "default", "priority": float64(0)}) {
				podSpec[k] = v
			}
			pod := obj{"metadata": child("ReplicaSet", name+"-rs", name+"-pod"), "spec": podSpec}
			_, h := standardDAVDeployment(t)
			h.ExchangeDAVImage = app["image"].(string)
			kind, caller, object := "Deployment", "exchange-dav-publisher", dep
			switch test {
			case "pod", "stale-parent", "orphan":
				kind, caller, object = "Pod", "controller", pod
				if test == "stale-parent" {
					mapOf(dep, "metadata")["uid"] = "replaced"
				}
				if test == "orphan" {
					delete(mapOf(rs, "metadata"), "ownerReferences")
				}
			case "rs":
				kind, caller, object = "ReplicaSet", "controller", rs
			case "suspended":
				info.Suspended = true
			case "wrong-owner":
				info.Owner = volume
			case "corrupt-pvc":
				mapOf(pvc, "metadata")["uid"] = owner
			case "old-uid":
				info.ProjectUID++
			case "old-handle":
				info.ProjectHandle = "pvc-" + owner
			case "legacy-active":
				info.ExchangePhase = "ready"
			case "foreign-service":
				info.ProjectViewID = strings.Repeat("2", 32)
			case "wrong-secret":
				mapOf(spec["volumes"].([]any)[0].(obj), "secret")["secretName"] = "unexpected"
			case "untrusted":
				caller = "provisioner"
			case "other-home":
				mapOf(spec["volumes"].([]any)[4].(obj), "persistentVolumeClaim")["claimName"] = "home-other"
			case "extra-container":
				spec["containers"] = []any{app, app}
			case "image":
				app["image"] = "other"
			case "wrong-installer":
				spec["initContainers"].([]any)[0].(obj)["command"] = []any{"wrong"}
			case "credentials-env":
				app["env"] = []any{obj{"name": "X", "value": "1"}}
			case "host":
				spec["hostNetwork"] = true
			case "replace-exec":
				app["args"].([]any)[2] = "--data-dir=/personal"
			case "placement":
				spec["nodeName"] = "other"
			case "selector":
				ds["selector"] = obj{}
			case "replicas":
				ds["replicas"] = 2
			}
			lookup := map[string]obj{
				"/api/v1/namespaces/" + ns + "/persistentvolumeclaims/" + claim:   pvc,
				"/apis/apps/v1/namespaces/" + ns + "/deployments/" + name:         dep,
				"/apis/apps/v1/namespaces/" + ns + "/replicasets/" + name + "-rs": rs,
			}
			api := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if data, ok := lookup[r.URL.Path]; ok && r.Method == "GET" {
					json.NewEncoder(w).Encode(data)
					return
				}
				http.NotFound(w, r)
			}))
			defer api.Close()
			h.Client, err = kube.New(api.URL, "", nil)
			if err != nil {
				t.Fatal(err)
			}
			req := &admissionRequest{Kind: groupVersionKind{Kind: kind}, Namespace: ns, Operation: "CREATE", Object: mustJSON(object)}
			workload, err := parseObject(req)
			if err != nil {
				t.Fatal(err)
			}
			result := h.reviewExchangeDAV(context.Background(), req, &admissionResponse{Allowed: true}, workload, info, caller)
			want := test == "deployment" || test == "rs" || test == "pod"
			if result.Allowed != want {
				t.Fatalf("allowed=%v status=%v", result.Allowed, result.Status)
			}
		})
	}
}
