package homegrace

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
	"lab.example.org/lab-runtime/internal/training"
)

func verifiedTraining(t *testing.T) (policy.User, policy.TrainingPlan, object, object) {
	t.Helper()
	p := policy.TrainingPlan{ID: "11111111-1111-4111-8111-222222222222", Owner: owner, UID: 31101, Volume: "pvc-33333333-3333-4333-8333-333333333333",
		Phase: "train", Status: "running", Seconds: 600, Deadline: time.Now().UTC().Truncate(time.Second).Add(10 * time.Minute),
		JobUID: "44444444-4444-4444-8444-444444444444", PodUID: "55555555-5555-4555-8555-555555555555", Contract: strings.Repeat("a", 64),
		Spec: policy.TrainingSpec{Project: "task", Script: "train.py", CPU: 1, MemoryGiB: 2, Minutes: 10}}
	u := policy.User{UserID: owner, Namespace: policy.NamespaceFor(owner), Status: "active",
		Home: policy.HomeProjection{Ready: true, Initialized: true, BackendKind: "longhorn", CSIDriver: "driver.longhorn.io", StorageClass: "lab-home-longhorn",
			Claim: policy.HomeClaimFor(owner), Volume: p.Volume}}
	job, err := training.Build(p, false)
	if err != nil {
		t.Fatal(err)
	}
	obj(job, "metadata")["uid"] = p.JobUID
	spec := obj(job, "spec")
	spec["manualSelector"] = false
	spec["selector"] = object{"matchLabels": object{"batch.kubernetes.io/controller-uid": p.JobUID}}
	tpl := obj(spec, "template")
	lab := obj(obj(tpl, "metadata"), "labels")
	for _, prefix := range []string{"", "batch.kubernetes.io/"} {
		lab[prefix+"controller-uid"] = p.JobUID
		lab[prefix+"job-name"] = training.Name(p)
	}
	s := obj(tpl, "spec")
	s["dnsPolicy"] = "ClusterFirst"
	s["schedulerName"] = "default-scheduler"
	c := list(s, "containers")[0].(object)
	c["terminationMessagePath"] = "/dev/termination-log"
	c["terminationMessagePolicy"] = "File"
	raw, _ := json.Marshal(s)
	ps := object{}
	if err := json.Unmarshal(raw, &ps); err != nil {
		t.Fatal(err)
	}
	defaults(ps)
	ps["nodeName"] = "lab-t4-02"
	pod := object{"apiVersion": "v1", "kind": "Pod", "spec": ps,
		"metadata": object{"name": training.Name(p) + "-abcd1", "generateName": training.Name(p) + "-", "namespace": u.Namespace, "labels": lab, "uid": p.PodUID,
			"ownerReferences": []any{object{"kind": "Job", "apiVersion": "batch/v1", "name": training.Name(p), "uid": p.JobUID, "controller": true, "blockOwnerDeletion": true}}},
		"status": object{"phase": "Running", "conditions": []any{object{"type": "Ready", "status": "True"}}}}
	if err := training.MatchJob(p, job); err != nil {
		t.Fatal(err)
	}
	if err := training.MatchPod(p, pod, true); err != nil {
		t.Fatal(err)
	}
	return u, p, job, pod
}

func TestTrainingHandoff(t *testing.T) {
	u, p, job, pod := verifiedTraining(t)
	b, ok := TaskCandidate(u, pod, p)
	if !ok || b.TaskID() != p.ID {
		t.Fatal("no handoff")
	}
	if _, ok := Candidate(u, pod); ok {
		t.Fatal("training mistaken for an interactive workspace")
	}
	candidate := b.Pod()
	defaults(obj(candidate, "spec"))
	if got, ok := Match(candidate, owner, false); !ok || got != b || training.IsTask(candidate) {
		t.Fatal("invalid training handoff")
	}
	for _, edit := range []func(*policy.TrainingPlan){
		func(p *policy.TrainingPlan) { p.PodUID = owner },
		func(p *policy.TrainingPlan) { p.JobUID = owner },
		func(p *policy.TrainingPlan) { p.Volume = "pvc-" + owner },
		func(p *policy.TrainingPlan) { p.Owner = p.ID },
		func(p *policy.TrainingPlan) { p.Phase = "prepare" },
		func(p *policy.TrainingPlan) { p.Status = "stopping" },
		func(p *policy.TrainingPlan) { p.Deadline = time.Now().Add(-time.Second) },
		func(p *policy.TrainingPlan) { p.Spec.MemoryGiB++ },
	} {
		q := p
		edit(&q)
		if _, ok := TaskCandidate(u, pod, q); ok {
			t.Fatal("task mismatch accepted")
		}
	}

	root := "/api/v1/namespaces/" + u.Namespace
	pvc := object{"metadata": object{"uid": b.PVCUID, "name": u.Home.Claim, "namespace": u.Namespace,
		"labels": object{project.OwnerIDLabel: owner, project.ManagedByLabel: project.ManagedByValue, "lab.example/home-backend": "longhorn"}},
		"spec":   object{"volumeName": u.Home.Volume, "storageClassName": u.Home.StorageClass, "accessModes": []any{"ReadWriteMany"}},
		"status": object{"phase": "Bound"}}
	for _, mode := range []string{"ok", "suspended", "gone", "different", "stopped", "notready", "nomember"} {
		t.Run(mode, func(t *testing.T) {
			observed := p
			j, k := object{}, object{}
			// Preserve the request deadline in the embedded command.
			cpy := func(src, dest object) {
				data, _ := json.Marshal(src)
				if err := json.Unmarshal(data, &dest); err != nil {
					t.Fatal(err)
				}
			}
			cpy(job, j)
			cpy(pod, k)
			switch mode {
			case "suspended":
				obj(j, "spec")["suspend"] = true
			case "gone":
				obj(j, "metadata")["deletionTimestamp"] = "now"
			case "different":
				obj(k, "metadata")["uid"] = owner
			case "stopped":
				observed.Status = "stopping"
			case "notready":
				obj(k, "status")["conditions"] = nil
			}
			api := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if r.Method != "GET" {
					t.Error("write during handoff check")
					return
				}
				switch r.URL.Path {
				case root + "/persistentvolumeclaims/" + u.Home.Claim:
					json.NewEncoder(w).Encode(pvc)
				case root + "/pods/" + b.Parent:
					json.NewEncoder(w).Encode(k)
				case "/apis/batch/v1/namespaces/" + u.Namespace + "/jobs/" + training.Name(p):
					json.NewEncoder(w).Encode(j)
				case "/internal/v1/training/jobs/" + p.ID:
					json.NewEncoder(w).Encode(observed)
				default:
					http.NotFound(w, r)
				}
			}))
			defer api.Close()
			client, err := kube.New(api.URL, "", nil)
			if err != nil {
				t.Fatal(err)
			}
			plans := policy.New(api.URL, "test")
			if mode == "nomember" {
				plans = nil
			}
			if err := b.Check(context.Background(), client, plans); (err == nil) != (mode == "ok") {
				t.Fatalf("unexpected result %v", err)
			}
		})
	}
}
