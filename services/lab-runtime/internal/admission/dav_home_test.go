package admission

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"testing"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

func TestDAVPersonalAdmission(t *testing.T) {
	type object = map[string]any
	const owner = "11111111-1111-4111-8111-111111111111"
	const volume = "22222222-2222-4222-8222-222222222222"
	const exchange = "00000000-0000-0000-0000-000000000065"
	ns, claim := policy.NamespaceFor(owner), policy.HomeClaimFor(owner)
	release, err := os.ReadFile("../davrelease/release.json")
	if err != nil {
		t.Fatal(err)
	}
	for _, test := range []string{"ok", "old-handle", "missing", "other-owner", "suspended", "moved", "uncached", "wrong-volume", "wrong-claim", "not-ready", "not-rwx", "installer", "env", "claim-in-installer", "not-pinned", "extra", "alternate-command", "other-base", "bad-args", "init-omitted", "untrusted-caller"} {
		t.Run(test, func(t *testing.T) {
			var layout object
			if err := json.Unmarshal(release, &layout); err != nil {
				t.Fatal(err)
			}
			id := strings.Repeat("1", 32)
			info := namespaceInfo{Owner: owner, HomeClaim: claim, HomeReady: true, ExchangeStorageID: id,
				ExchangeClaim: "exchange-" + id, ExchangePhase: "ready", ExchangeGeneration: 1, ExchangeUID: 31011,
				ExchangePVCUID: exchange, ExchangeVolumeHandle: "pvc-" + exchange}
			label := object{project.OwnerIDLabel: owner, "lab.example/home-backend": "longhorn"}
			meta := object{"name": claim, "namespace": ns, "uid": volume, "labels": label}
			volumeSpec := object{"volumeName": "pvc-" + volume, "storageClassName": "lab-home-longhorn", "accessModes": []any{"ReadWriteMany"}}
			pvc := object{"metadata": meta, "spec": volumeSpec, "status": object{"phase": "Bound"}}
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if r.Method != "GET" || r.URL.Path != "/api/v1/namespaces/"+ns+"/persistentvolumeclaims/"+claim || test == "missing" {
					http.NotFound(w, r)
					return
				}
				json.NewEncoder(w).Encode(pvc)
			}))
			defer server.Close()
			client, err := kube.New(server.URL, "", nil)
			if err != nil {
				t.Fatal(err)
			}
			obj, h := standardDAVDeployment(t)
			h.Client = client
			caller := "exchange-dav-publisher"
			spec := mapOf(mapOf(mapOf(obj, "spec"), "template"), "spec")
			installer := mapOf(layout, "init")
			spec["initContainers"] = []any{installer}
			home := object{"claimName": claim}
			volumes := append(spec["volumes"].([]any), layout["volumes"].([]any)...)
			spec["volumes"] = append(volumes, object{"name": "personal", "persistentVolumeClaim": home})
			app := spec["containers"].([]any)[0].(object)
			app["volumeMounts"] = append(app["volumeMounts"].([]any), layout["mounts"].([]any)...)
			app["command"] = layout["command"]
			app["args"] = append(app["args"].([]any), "--home-source=pvc-"+volume)
			switch test {
			case "old-handle":
				meta["uid"] = owner
			case "suspended":
				info.Suspended = true
			case "not-ready":
				info.HomeReady = false
			case "other-owner":
				label[project.OwnerIDLabel] = volume
			case "moved":
				meta["deletionTimestamp"] = "now"
			case "uncached":
				installer["imagePullPolicy"] = "Always"
			case "wrong-volume":
				volumeSpec["volumeName"] = "pvc-" + owner
			case "wrong-claim":
				home["claimName"] = "home-other"
			case "not-rwx":
				volumeSpec["accessModes"] = []any{"ReadWriteOnce"}
			case "installer":
				installer["command"] = []any{"wrong"}
			case "env":
				app["env"] = []any{object{"name": "TEST", "value": "1"}}
			case "claim-in-installer":
				installer["volumeMounts"] = app["volumeMounts"]
			case "not-pinned":
				installer["image"] = "other"
			case "extra":
				spec["volumes"] = append(spec["volumes"].([]any), object{"name": "more"})
			case "alternate-command":
				app["command"] = []any{"/tmp/other"}
			case "other-base":
				app["image"] = "other"
			case "bad-args":
				app["args"].([]any)[1] = "--data-dir=/personal"
			case "init-omitted":
				delete(spec, "initContainers")
			case "untrusted-caller":
				caller = "provisioner"
			}
			workload, err := Parse("Deployment", obj)
			if err != nil {
				t.Fatal(err)
			}
			workload.Namespace = ns
			req := &admissionRequest{Kind: groupVersionKind{Kind: "Deployment"}, Namespace: ns, Operation: "CREATE", Object: mustJSON(obj)}
			resp := h.reviewExchangeDAV(context.Background(), req, &admissionResponse{Allowed: true}, workload, info, caller)
			if resp.Allowed != (test == "ok") {
				t.Fatalf("allowed=%v status=%v", resp.Allowed, resp.Status)
			}
		})
	}
}
