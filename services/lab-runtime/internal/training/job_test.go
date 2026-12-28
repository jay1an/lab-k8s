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
	if c["image"] != "lab.local/gpu-dev@sha256:c6520313a2c23698f88cc0d69fde6c1b35f1a9eb65bfb475729b69b633420fed" || c["imagePullPolicy"] != "Never" {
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

func TestTrainingNestedInput(t *testing.T) {
	for _, input := range []string{"my model/图像/train samples", "my model/data", "my model", "my model-2/data", "other/data", ""} {
		t.Run(input, func(t *testing.T) {
			p := plan()
			p.JobUID, p.Spec.Input = testJob, input
			pod := fixturePod(p)
			if err := MatchPod(p, pod, false); err != nil {
				t.Fatal(err)
			}
			container := field(pod, "spec")["containers"].([]any)[0].(obj)
			mounts := container["volumeMounts"].([]any)
			want := map[string]bool{}
			if input != "" {
				want["/input"] = true
			}
			switch input {
			case "my model/data":
				want["/run/lab/project/data"] = true
			case "my model/图像/train samples":
				want["/run/lab/project/图像/train samples"] = true
			}
			var nested obj
			for _, raw := range mounts {
				m := raw.(obj)
				if m["name"] != "home" {
					continue
				}
				dst := str(m, "mountPath")
				if dst == "/run/lab" && m["subPath"] == "LabRuns/"+p.ID {
					continue
				}
				if !want[dst] || m["subPath"] != input || m["readOnly"] != true {
					t.Fatalf("unexpected input mount %v", m)
				}
				delete(want, dst)
				if dst != "/input" {
					nested = m
				}
			}
			if len(want) != 0 {
				t.Fatalf("missing %v", want)
			}
			if nested != nil {
				nested["readOnly"] = false
				if MatchPod(p, pod, false) == nil {
					t.Fatal("writable nested input accepted")
				}
				nested["readOnly"] = true
				nested["subPath"] = "other/data"
				if MatchPod(p, pod, false) == nil {
					t.Fatal("incorrect nested input accepted")
				}
			}
			p.Status, p.Phase, p.Claims, p.Seconds = "preparing", "prepare", nil, 300
			prepare := fixturePod(p)
			c := field(prepare, "spec")["containers"].([]any)[0].(obj)
			for _, raw := range c["volumeMounts"].([]any) {
				m := raw.(obj)
				if m["name"] == "home" && m["mountPath"] != "/source" {
					t.Fatal("input alias during preparation")
				}
			}
		})
	}
}

type broker struct {
	p       Plan
	events  []string
	outcome Report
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
		b.outcome = r
		b.p.Status = "stopping"
	case "retired":
		b.p.Status = "failed"
		if b.outcome.Event == "completed" {
			b.p.Status = "succeeded"
		}
	}
	return b.p, nil
}

func TestTrainingRestartAndRetirement(t *testing.T) {
	for _, tc := range []struct {
		name, phase   string
		state         obj
		event, reason string
	}{
		{"success", "Succeeded", obj{"terminated": obj{"exitCode": 0}}, "completed", ""},
		{"evicted", "Failed", obj{"waiting": obj{"reason": "ContainerStatusUnknown"}}, "failed", "pod_failed"},
		{"missing state", "Failed", nil, "failed", "pod_failed"},
		{"inconsistent zero exit", "Failed", obj{"terminated": obj{"exitCode": 0}}, "failed", "pod_failed"},
		{"out of memory", "Failed", obj{"terminated": obj{"exitCode": 137, "reason": "OOMKilled"}}, "failed", "oom"},
		{"python error", "Failed", obj{"terminated": obj{"exitCode": 1}}, "failed", "script_error"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			status := obj{"phase": tc.phase, "containerStatuses": []any{obj{"state": tc.state}}}
			testRetirement(t, status, tc.event, tc.reason)
		})
	}
}

func testRetirement(t *testing.T, terminal obj, event, reason string) {
	b := &broker{p: plan()}
	var job, pod obj
	var created, deleted, patched int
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
				patched++
				if patched == 1 {
					metadata(job)["resourceVersion"] = "124"
					w.WriteHeader(http.StatusConflict)
					return
				}
				var patch obj
				if err := json.NewDecoder(r.Body).Decode(&patch); err != nil || metadata(patch)["resourceVersion"] != "124" || UID(patch) != testJob {
					t.Error("stale or unbound Job patch")
				}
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
	if created != 1 || patched != 2 || suspended(job) {
		t.Fatal("duplicate Job")
	}
	pod = fixturePod(b.p)
	pod["status"] = obj{"phase": "Running", "containerStatuses": []any{obj{"state": obj{"running": obj{}}}}}
	must()
	if b.p.PodUID != testPod {
		t.Fatal("missing observed Pod")
	}
	pod["status"] = terminal
	must()
	if b.p.Status != "stopping" || b.outcome.Event != event || b.outcome.Reason != reason ||
		b.outcome.JobUID != testJob || b.outcome.PodUID != testPod {
		t.Fatalf("terminal report %s/%s, events %v", b.outcome.Event, b.outcome.Reason, b.events)
	}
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
	want := "failed"
	if event == "completed" {
		want = "succeeded"
	}
	if b.p.Status != want {
		t.Fatalf("retired task status %q, expected %q", b.p.Status, want)
	}
	if !reflect.DeepEqual(b.events, []string{"bound", "running", event, "retired"}) {
		t.Fatal(b.events)
	}
}

func TestTrainingLogContract(t *testing.T) {
	p := plan()
	p.JobUID, p.PodUID = testJob, testPod
	pod := fixturePod(p)
	other := fixturePod(p)
	metadata(other)["uid"] = testPVC
	for _, tc := range []struct {
		name       string
		readback   obj
		code       int
		text, want string
	}{
		{"success", pod, 200, "\x1b[1m训练\x1b[0m loss\t1.0\u202e\n", "训练 loss\t1.0\n"},
		{"partial rune", pod, 200, "a\xe5\xae", "a"},
		{"new identity", other, 200, "stale content", ""},
		{"failure", pod, 403, "server error", ""},
		{"generous proxy", pod, 200, strings.Repeat("x", 12289), ""},
	} {
		t.Run(tc.name, func(t *testing.T) {
			api := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if strings.HasSuffix(r.URL.Path, "/log") {
					q := r.URL.Query()
					if r.Header.Get("Accept") != "*/*" || q.Get("container") != "task" || q.Get("tailLines") != "100" || q.Get("limitBytes") != "12288" {
						t.Error("unbounded or unsupported log request")
						w.WriteHeader(406)
						return
					}
					w.WriteHeader(tc.code)
					io.WriteString(w, tc.text)
					return
				}
				json.NewEncoder(w).Encode(tc.readback)
			}))
			defer api.Close()
			client, err := kube.New(api.URL, "", nil)
			if err != nil {
				t.Fatal(err)
			}
			c := Controller{Kube: client}
			if got := c.tail(context.Background(), p, pod); got != tc.want {
				t.Fatalf("unexpected log length %d", len(got))
			}
		})
	}
}
