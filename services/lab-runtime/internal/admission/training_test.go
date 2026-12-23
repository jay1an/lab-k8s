package admission

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/training"
)

func TestTrainingAdmissionStartsOnlyBoundSuspendedJob(t *testing.T) {
	const owner = "00000000-0000-4000-8000-000000000002"
	const uid = "00000000-0000-4000-8000-000000000003"
	const pvc = "00000000-0000-4000-8000-000000000004"
	p := policy.TrainingPlan{ID: "00000000-0000-4000-8000-000000000001", Owner: owner, UID: 31101, Volume: "pvc-" + pvc, Phase: "prepare", Seconds: 300, Spec: policy.TrainingSpec{Project: "model", Script: "train.py", CPU: 1, MemoryGiB: 2, Minutes: 20}, Status: "preparing", Deadline: time.Now().Add(5 * time.Minute)}
	ns := policy.NamespaceFor(owner)
	name := policy.HomeClaimFor(owner)
	info := namespaceInfo{Owner: owner, HomeClaim: name}
	type obj = map[string]any
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/internal/v1/training/jobs/"+p.ID {
			json.NewEncoder(w).Encode(p)
			return
		}
		if r.URL.Path == "/api/v1/namespaces/"+ns+"/persistentvolumeclaims/"+name {
			json.NewEncoder(w).Encode(obj{"metadata": obj{"uid": pvc, "namespace": ns, "name": name},
				"status": obj{"phase": "Bound"}, "spec": obj{"storageClassName": "lab-home-longhorn", "volumeName": "pvc-" + pvc, "accessModes": []string{"ReadWriteMany"}}})
			return
		}
		http.NotFound(w, r)
	}))
	defer server.Close()
	client, err := kube.New(server.URL, "", nil)
	if err != nil {
		t.Fatal(err)
	}
	h := Handler{Namespace: "lab-runtime-system", ServiceAccount: "lab-runtime", Client: client, TrainingOwners: []string{owner}, TrainingPolicy: policy.New(server.URL, "test")}
	req := &admissionRequest{Kind: groupVersionKind{Group: "batch", Version: "v1", Kind: "Job"}, Resource: groupVersionResource{Group: "batch", Version: "v1", Resource: "jobs"}, Namespace: ns, Operation: "CREATE"}
	allowed := func(want bool) {
		t.Helper()
		r := h.trainingReview(context.Background(), req, &admissionResponse{Allowed: true}, info)
		if r == nil || r.Allowed != want {
			t.Fatalf("want %t, got %+v", want, r)
		}
	}
	job, err := training.Build(p, true)
	if err != nil {
		t.Fatal(err)
	}
	meta := mapOf(job, "metadata")
	meta["uid"] = uid
	spec := mapOf(job, "spec")
	spec["manualSelector"] = false
	spec["selector"] = obj{"matchLabels": obj{"batch.kubernetes.io/controller-uid": uid}}
	tpl := mapOf(spec, "template")
	labels := mapOf(mapOf(tpl, "metadata"), "labels")
	for _, prefix := range []string{"", "batch.kubernetes.io/"} {
		labels[prefix+"controller-uid"] = uid
		labels[prefix+"job-name"] = training.Name(p)
	}
	ps := mapOf(tpl, "spec")
	ps["dnsPolicy"] = "ClusterFirst"
	ps["schedulerName"] = "default-scheduler"
	c := ps["containers"].([]any)[0].(obj)
	c["terminationMessagePath"] = "/dev/termination-log"
	c["terminationMessagePolicy"] = "File"
	req.Object, _ = json.Marshal(job)
	req.UserInfo.Username = "system:serviceaccount:lab-coder-official:coder"
	allowed(false)
	req.UserInfo.Username = "system:serviceaccount:lab-runtime-system:lab-runtime"
	allowed(true)
	req.OldObject = req.Object
	spec["suspend"] = false
	req.Object, _ = json.Marshal(job)
	allowed(false)
	req.Operation = "UPDATE"
	allowed(false)
	p.JobUID = uid
	allowed(true)
	info.Suspended = true
	allowed(false)
	info.Suspended = false
	c["image"] = "unverified"
	req.Object, _ = json.Marshal(job)
	allowed(false)
	c["image"] = training.Image
	req.Object, _ = json.Marshal(job)
	p.Status = "stopping"
	allowed(false)
}
