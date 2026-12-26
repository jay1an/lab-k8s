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
	h.TrainingOwners = nil
	allowed(false)
	info.ManagedTraining = true
	allowed(false)
	h.ManagedStudents = true
	allowed(true)
	info.ManagedTraining = false
	allowed(false)
	info.ManagedTraining = true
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
	image := c["image"]
	c["image"] = "unverified"
	req.Object, _ = json.Marshal(job)
	allowed(false)
	c["image"] = image
	req.Object, _ = json.Marshal(job)
	p.Status = "stopping"
	allowed(false)
}

func TestTrainingFinalizers(t *testing.T) {
	type object = map[string]any
	const owner = "00000000-0000-4000-8000-000000000002"
	const jobUID = "00000000-0000-4000-8000-000000000003"
	const podUID = "00000000-0000-4000-8000-000000000004"
	const task = "00000000-0000-4000-8000-000000000005"
	const foreground = "foregroundDeletion"
	const tracking = "batch.kubernetes.io/job-tracking"
	ns := policy.NamespaceFor(owner)
	parent := "lab-train-" + task
	name := parent + "-abcde"
	for _, tc := range []struct {
		name, actor   string
		before, after []string
		ok            bool
	}{
		{"completed", gcUsername, []string{foreground}, nil, true},
		{"gcFirst", gcUsername, []string{foreground, tracking}, []string{tracking}, true},
		{"jobFirst", jobController, []string{foreground, tracking}, []string{foreground}, true},
		{"tracking", jobController, []string{tracking}, nil, true},
		{"trackingReversed", jobController, []string{tracking, foreground}, []string{foreground}, true},
		{"jobBoth", jobController, []string{tracking, foreground}, nil, false},
		{"gcBoth", gcUsername, []string{tracking, foreground}, nil, false},
		{"jobOther", jobController, []string{foreground}, nil, false},
		{"gcOther", gcUsername, []string{tracking}, nil, false},
		{"other", "ordinary", []string{foreground}, nil, false},
		{"notDeleting", gcUsername, []string{foreground}, nil, false},
		{"differentJob", gcUsername, []string{foreground}, nil, false},
		{"differentOwner", gcUsername, []string{foreground}, nil, false},
		{"specChanged", gcUsername, []string{foreground}, nil, false},
		{"statusChanged", jobController, []string{tracking}, nil, false},
		{"ownerChanged", gcUsername, []string{foreground}, nil, false},
		{"otherResource", gcUsername, []string{foreground}, nil, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			h := Handler{}
			req := &admissionRequest{Kind: groupVersionKind{Version: "v1", Kind: "Pod"}, Resource: groupVersionResource{Version: "v1", Resource: "pods"}, Namespace: ns, Name: name, Operation: "UPDATE"}
			req.UserInfo.Username = tc.actor
			labels := object{"app": training.App, training.Managed: "lab-runtime", training.Owner: owner, training.Label: task, training.Phase: "train"}
			for _, prefix := range []string{"", "batch.kubernetes.io/"} {
				labels[prefix+"controller-uid"] = jobUID
				labels[prefix+"job-name"] = parent
			}
			ref := object{"kind": "Job", "apiVersion": "batch/v1", "controller": true, "blockOwnerDeletion": true, "uid": jobUID, "name": parent}
			meta := object{"name": name, "generateName": parent + "-", "namespace": ns, "uid": podUID, "ownerReferences": []any{ref}, "labels": labels, "finalizers": tc.before, "deletionTimestamp": "2026-12-23T13:25:12Z"}
			obj := object{"apiVersion": "v1", "kind": "Pod", "metadata": meta}
			switch tc.name {
			case "notDeleting", "tracking":
				delete(meta, "deletionTimestamp")
			case "differentJob":
				ref["uid"] = owner
			case "differentOwner":
				labels[training.Owner] = jobUID
			case "otherResource":
				req.Resource.Resource = "jobs"
			}
			req.OldObject, _ = json.Marshal(obj)
			if tc.after == nil {
				delete(meta, "finalizers")
			} else {
				meta["finalizers"] = tc.after
			}
			switch tc.name {
			case "specChanged":
				obj["spec"] = object{"nodeName": "other"}
			case "statusChanged":
				obj["status"] = object{"phase": "Running"}
			case "ownerChanged":
				ref["uid"] = owner
			}
			req.Object, _ = json.Marshal(obj)
			r := h.trainingReview(context.Background(), req, &admissionResponse{Allowed: true}, namespaceInfo{Owner: owner, Suspended: true})
			if r == nil || r.Allowed != tc.ok {
				t.Fatalf("wanted %v, received %+v", tc.ok, r)
			}
		})
	}
}
