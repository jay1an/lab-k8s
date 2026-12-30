package training

import (
	"strings"
	"testing"
	"time"
)

func TestPodReportRequiresTerminalEvidence(t *testing.T) {
	p := ddpPlan()
	now := dispatchedAt(p)
	good := obj{"exitCode": float64(0)}
	bad := obj{"exitCode": float64(65), "message": "gpu_mismatch\n"}
	for _, tc := range []struct {
		name, phase   string
		state         obj
		age           time.Duration
		event, reason string
	}{
		{"scheduler", "Pending", nil, time.Second, "observed", ""},
		{"scheduler timeout", "Pending", nil, 121 * time.Second, "failed", "schedule_failed"},
		{"waiting for container", "Running", obj{"waiting": obj{}}, time.Second, "observed", ""},
		{"process started", "Running", obj{"running": obj{}}, time.Second, "running", ""},
		{"exit before final phase", "Running", obj{"terminated": good}, time.Second, "observed", ""},
		{"missing exit status", "Succeeded", nil, time.Second, "failed", "pod_failed"},
		{"no container state", "Failed", nil, time.Second, "failed", "pod_failed"},
		{"invalid fractional exit", "Succeeded", obj{"terminated": obj{"exitCode": 0.1}}, time.Second, "failed", "pod_failed"},
		{"invalid exit type", "Succeeded", obj{"terminated": obj{"exitCode": "0"}}, time.Second, "failed", "pod_failed"},
		{"malformed out of memory", "Failed", obj{"terminated": obj{"reason": "OOMKilled"}}, time.Second, "failed", "oom"},
		{"gpu contract", "Failed", obj{"terminated": bad}, time.Second, "failed", "gpu_mismatch"},
		{"program exit 124", "Failed", obj{"terminated": obj{"exitCode": float64(124)}}, time.Second, "failed", "script_error"},
		{"controller timeout", "Failed", obj{"terminated": obj{"exitCode": float64(124)}}, 599 * time.Second, "failed", "deadline"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			status := obj{"phase": tc.phase}
			if tc.state != nil {
				status["containerStatuses"] = []any{obj{"state": tc.state}}
			}
			pod := obj{"status": status, "metadata": obj{"uid": testPod}, "spec": obj{"nodeName": p.Placement.Node}}
			got := podReport(p, pod, now.Add(tc.age))
			if got.Node != p.Placement.Node || got.PodUID != testPod || got.Event != tc.event || got.Reason != tc.reason {
				t.Fatalf("unexpected observation %+v", got)
			}
		})
	}
}

func TestPrepareRequiresSuccessAndContentDigest(t *testing.T) {
	p := plan()
	p.Phase = "prepare"
	checksum := strings.Repeat("a", 64)
	for _, tc := range []struct {
		phase, message         string
		code                   float64
		want, reason, contract string
	}{
		{"Failed", checksum, 0, "failed", "pod_failed", ""},
		{"Succeeded", "", 0, "failed", "prepare_error", ""},
		{"Succeeded", checksum + "\n", 0, "completed", "", checksum},
		{"Failed", "script_empty", 65, "failed", "script_empty", ""},
		{"Failed", "internal text", 65, "failed", "prepare_error", ""},
	} {
		term := obj{"exitCode": tc.code, "message": tc.message}
		pod := obj{"status": obj{"phase": tc.phase, "containerStatuses": []any{obj{"state": obj{"terminated": term}}}}}
		got := podReport(p, pod, time.Now())
		if got.Event != tc.want || got.Reason != tc.reason || got.Contract != tc.contract {
			t.Errorf("unexpected preparation report %+v", got)
		}
	}
}

func TestTrainingGPUInterval(t *testing.T) {
	p := ddpPlan()
	now := dispatchedAt(p).Add(time.Minute)
	term := obj{"startedAt": now.Add(-10 * time.Second).Format(time.RFC3339Nano), "finishedAt": now.Format(time.RFC3339Nano), "exitCode": float64(0)}
	pod := obj{"status": obj{"phase": "Succeeded", "containerStatuses": []any{obj{"state": obj{"terminated": term}}}}}
	r := podReport(p, pod, now)
	if r.Event != "completed" || r.GPUInterval == nil || r.GPUInterval.FinishedAt == nil ||
		r.GPUInterval.FinishedAt.Sub(r.GPUInterval.StartedAt) != 10*time.Second {
		t.Fatal("missed short job", r)
	}
	p.Phase = "prepare"
	if podReport(p, pod, now).GPUInterval != nil {
		t.Fatal("preparation counted")
	}
	p.Phase = "train"
	term["startedAt"] = "invalid"
	if r = podReport(p, pod, now); r.GPUInterval != nil || r.Event != "completed" {
		t.Fatal("bad time blocked retirement")
	}
}
