package training

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"reflect"
	"strings"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
)

const (
	testID    = "00000000-0000-4000-8000-000000000001"
	testOwner = "00000000-0000-4000-8000-000000000002"
	testJob   = "00000000-0000-4000-8000-000000000003"
	testPod   = "00000000-0000-4000-8000-000000000004"
	testPVC   = "00000000-0000-4000-8000-000000000005"
)

func plan() Plan {
	return Plan{ID: testID, Owner: testOwner, UID: 31101, Volume: "pvc-" + testPVC, Phase: "train", Seconds: 600,
		Spec:   policy.TrainingSpec{Project: "my model", Script: "scripts/train.py", Args: []string{"--model", "a b"}, Input: "inputs/flowers", CPU: 1, MemoryGiB: 2, Minutes: 10},
		Status: "starting", Claims: []string{"datasets", "models"}, Deadline: time.Now().Add(10 * time.Minute), Contract: strings.Repeat("a", 64)}
}
func serverJob(job obj) obj {
	metadata(job)["uid"] = testJob
	metadata(job)["resourceVersion"] = "123"
	spec := field(job, "spec")
	spec["manualSelector"] = false
	spec["selector"] = obj{"matchLabels": obj{"batch.kubernetes.io/controller-uid": testJob}}
	template := field(spec, "template")
	childLabels(field(metadata(template), "labels"), str(metadata(job), "name"), testJob)
	defaults(field(template, "spec"), false)
	return job
}
func fixturePod(p Plan) obj {
	j, _ := Build(p, false)
	template := field(field(j, "spec"), "template")
	labels := field(metadata(template), "labels")
	childLabels(labels, Name(p), p.JobUID)
	spec := field(template, "spec")
	defaults(spec, true)
	return obj{"apiVersion": "v1", "kind": "Pod", "spec": spec,
		"metadata": obj{"namespace": Namespace(p), "name": Name(p) + "-abcd1", "generateName": Name(p) + "-", "uid": testPod, "labels": labels,
			"ownerReferences": []any{obj{"kind": "Job", "apiVersion": "batch/v1", "name": Name(p), "uid": p.JobUID, "controller": true, "blockOwnerDeletion": true}}}}
}
func TestTrainingJobContract(t *testing.T) {
	p := plan()
	p.JobUID = testJob
	raw, _ := Build(p, true)
	job := serverJob(raw)
	if err := MatchJob(p, job); err != nil {
		t.Fatal(err)
	}
	field(job, "spec")["parallelism"] = float64(2)
	if MatchJob(p, job) == nil {
		t.Fatal("unexpected parallelism accepted")
	}
	pod := fixturePod(p)
	if err := MatchPod(p, pod, false); err != nil {
		t.Fatal(err)
	}
	c := field(pod, "spec")["containers"].([]any)[0].(obj)
	if c["image"] != Image || c["imagePullPolicy"] != "Never" {
		t.Fatal("image drift")
	}
	mounts := c["volumeMounts"].([]any)
	for _, m := range mounts {
		v := m.(obj)
		switch v["mountPath"] {
		case "/input", "/models", "/datasets":
			if v["readOnly"] != true {
				t.Fatal("writable source")
			}
		case "/run/lab":
			if v["subPath"] != "LabRuns/"+p.ID {
				t.Fatal("entire home exposed")
			}
		case "/tmp", "/dev/shm":
		default:
			t.Fatal("unexpected mount")
		}
	}
	for _, mutate := range []func(obj){
		func(x obj) { field(x, "spec")["automountServiceAccountToken"] = true },
		func(x obj) { field(x, "spec")["hostPID"] = true },
		func(x obj) { field(x, "spec")["nodeName"] = "manual-node" },
		func(x obj) { field(x, "spec")["volumes"] = []any{} },
		func(x obj) { metadata(x)["ownerReferences"].([]any)[0].(obj)["uid"] = testPVC },
		func(x obj) { field(x, "spec")["containers"].([]any)[0].(obj)["command"] = []any{"changed"} },
		func(x obj) { field(metadata(x), "labels")["lab.example/workspace-id"] = testID },
	} {
		copy := fixturePod(p)
		mutate(copy)
		if MatchPod(p, copy, false) == nil {
			t.Fatal("unexpected Pod change accepted")
		}
	}
	for _, v := range []string{"", "..", "abc/../file", "~user/data", "a/.ssh", "LabRuns/job", "/home/foo"} {
		changed := p
		changed.Spec.Project = v
		if _, err := Build(changed, false); err == nil {
			t.Fatal("invalid path", v)
		}
	}
	p.Phase = "prepare"
	p.Status = "preparing"
	p.Seconds = 300
	p.Claims = nil
	p.Contract = ""
	p.Spec.Requirements = true
	job, err := Build(p, true)
	if err != nil {
		t.Fatal(err)
	}
	ps := field(field(field(job, "spec"), "template"), "spec")
	c = ps["containers"].([]any)[0].(obj)
	if ps["runtimeClassName"] != nil || field(field(c, "resources"), "limits")["nvidia.com/gpu"] != nil {
		t.Fatal("preparation acquired GPU")
	}
	if err := MatchJob(p, serverJob(job)); err != nil {
		t.Fatal(err)
	}
}

type broker struct {
	p      Plan
	events []string
}

func (b *broker) PollTraining(context.Context) ([]Plan, error)       { return []Plan{b.p}, nil }
func (b *broker) TrainingPlan(context.Context, string) (Plan, error) { return b.p, nil }
func (b *broker) ReportTraining(_ context.Context, _ string, r Report) (Plan, error) {
	b.events = append(b.events, r.Event)
	b.p.JobUID, b.p.PodUID = r.JobUID, r.PodUID
	switch r.Event {
	case "running":
		b.p.Status = "running"
	case "completed", "failed":
		b.p.Status = "stopping"
	case "retired":
		b.p.Status = "succeeded"
	}
	return b.p, nil
}

func TestTrainingRestartAndRetirement(t *testing.T) {
	b := &broker{p: plan()}
	var job, pod obj
	var created, deleted int
	var incomplete bool
	api := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		path := r.URL.Path
		var result obj
		switch {
		case strings.Contains(path, "/persistentvolumeclaims/"):
			result = obj{"metadata": obj{"uid": testPVC, "name": policy.HomeClaimFor(b.p.Owner), "namespace": Namespace(b.p)},
				"spec": obj{"accessModes": []any{"ReadWriteMany"}, "volumeName": b.p.Volume, "storageClassName": "lab-home-longhorn"}, "status": obj{"phase": "Bound"}}
		case strings.HasSuffix(path, "/pods"):
			items := []obj{}
			if pod != nil {
				items = append(items, pod)
			}
			result = obj{"items": items}
			if incomplete {
				result = obj{}
			}
		case strings.Contains(path, "/jobs"):
			switch r.Method {
			case "POST":
				if err := json.NewDecoder(r.Body).Decode(&job); err != nil {
					t.Error(err)
				}
				job = serverJob(job)
				if !suspended(job) {
					t.Error("started before binding")
				}
				created++
			case "PATCH":
				if b.p.JobUID != testJob {
					t.Error("unbound start")
				}
				field(job, "spec")["suspend"] = false
			case "DELETE":
				raw, _ := io.ReadAll(r.Body)
				if !strings.Contains(string(raw), testJob) || !strings.Contains(string(raw), "Foreground") {
					t.Error("missing deletion precondition")
				}
				deleted++
				job = nil
			}
			result = job
		case strings.HasSuffix(path, "/log"):
			io.WriteString(w, "log\n")
			return
		case strings.Contains(path, "/pods/"):
			result = pod
		default:
			t.Error("unknown API", path)
		}
		if result == nil && r.Method != "DELETE" {
			w.WriteHeader(404)
			return
		}
		json.NewEncoder(w).Encode(result)
	}))
	defer api.Close()
	client, err := kube.New(api.URL, "", nil)
	if err != nil {
		t.Fatal(err)
	}
	scan := func() error {
		// A new instance on every poll simulates leader changes.
		c := Controller{API: b, Kube: client, Owners: []string{testOwner}}
		return c.Scan(context.Background())
	}
	must := func() {
		t.Helper()
		if err := scan(); err != nil {
			t.Fatal(err)
		}
	}
	must()
	must()
	if created != 1 {
		t.Fatal("duplicate Job")
	}
	pod = fixturePod(b.p)
	pod["status"] = obj{"phase": "Running", "containerStatuses": []any{obj{"state": obj{"running": obj{}}}}}
	must()
	if b.p.PodUID != testPod {
		t.Fatal("missing observed Pod")
	}
	pod["status"] = obj{"phase": "Succeeded", "containerStatuses": []any{obj{"state": obj{"terminated": obj{"exitCode": 0}}}}}
	must()
	must()
	if b.p.Status != "stopping" || deleted != 1 {
		t.Fatal("released too early")
	}
	pod = nil
	incomplete = true
	if scan() == nil || b.p.Status != "stopping" {
		t.Fatal("released without complete listing")
	}
	incomplete = false
	must()
	if !reflect.DeepEqual(b.events, []string{"bound", "running", "completed", "retired"}) {
		t.Fatal(b.events)
	}
}
