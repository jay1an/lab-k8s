package training

import (
	"encoding/json"
	"strings"
	"time"

	"lab.example.org/lab-runtime/internal/policy"
	"lab.internal/training-hardware/resume"
)

func dispatchedAt(p Plan) time.Time {
	return p.Deadline.Add(-time.Duration(p.Seconds) * time.Second)
}

// Classify only an already-attested Pod. The Pod phase and the task exit
// describe different things. In particular an eviction can leave a waiting
// container, no exit status, or even the last successful process exit.
// Reporting failure starts foreground cleanup. Only retirement refunds quota.
func podReport(p Plan, pod obj, now time.Time) Report {
	r := Report{Event: "observed", PodUID: UID(pod)}
	if p.Placement != nil {
		r.Node = str(field(pod, "spec"), "nodeName")
	}
	status := field(pod, "status")
	if p.Pair != nil && p.NodeRank == 0 && r.Node != "" {
		r.LeaderIP = str(status, "podIP")
	}
	phase := str(status, "phase")
	if phase == "Pending" && now.Sub(dispatchedAt(p)) > 120*time.Second {
		r.Event, r.Reason = "failed", "schedule_failed"
		return r
	}
	states, _ := status["containerStatuses"].([]any)
	var container obj
	if len(states) == 1 {
		container, _ = states[0].(obj)
	}
	state := field(container, "state")
	if p.Phase == "train" {
		r.GPUInterval = policy.ContainerInterval(state)
	}
	if phase != "Succeeded" && phase != "Failed" {
		// The Pod can still be finalizing after the process exited. Wait
		// for its terminal phase before accepting results. Report a script
		// start only if the container itself is running.
		if phase == "Running" && field(state, "running") != nil {
			r.Event = "running"
		}
		return r
	}

	r.Event, r.Reason = "failed", "pod_failed"
	term := field(state, "terminated")
	code, valid := exitCode(term)
	if str(term, "reason") == "OOMKilled" {
		r.Reason = "oom"
		if valid && code != 0 {
			r.ExitCode = &code
		}
		return r
	}
	if !valid || (phase == "Failed" && code == 0) {
		return r
	}
	r.ExitCode = &code
	msg := strings.TrimSpace(str(term, "message"))
	switch {
	case code == 0 && p.Phase == "prepare" && p.Spec.Resume != nil:
		var receipt struct {
			Contract   string             `json:"contract"`
			Checkpoint *resume.Checkpoint `json:"checkpoint"`
		}
		if json.Unmarshal([]byte(msg), &receipt) == nil && receipt.Contract == p.Contract &&
			receipt.Checkpoint.Matches(p.Spec.Resume) {
			r.Event, r.Reason, r.Contract, r.Checkpoint = "completed", "", receipt.Contract, receipt.Checkpoint
		} else {
			r.Reason = "checkpoint_invalid"
		}
	case code == 0 && p.Phase == "prepare" && digest.MatchString(msg):
		r.Event, r.Reason, r.Contract = "completed", "", msg
	case code == 0 && p.Phase == "train":
		r.Event, r.Reason = "completed", ""
	case code == 124 && p.Deadline.Sub(now) < 2*time.Second:
		r.Reason = "deadline"
	case p.Phase == "prepare":
		r.Reason = "prepare_error"
		if allowedFailure(msg) {
			r.Reason = msg
		}
	case code == 65 && (msg == "project_changed" || msg == "gpu_mismatch" || msg == "checkpoint_changed"):
		r.Reason = msg
	default:
		r.Reason = "script_error"
	}
	return r
}

// The first script failure closes the whole run. Collect the other
// container's evidence before that report, without an extra API request,
// waiting for termination or accepting an unregistered sibling.
func failurePeer(root Plan, rank int, failed Report, pods []obj, at time.Time) *policy.TrainingPeerGPU {
	if root.Pair == nil || root.Phase != "train" || failed.Event != "failed" ||
		(failed.Reason != "oom" && failed.Reason != "script_error") ||
		failed.GPUInterval == nil || failed.GPUInterval.FinishedAt == nil {
		return nil
	}
	other := forRank(root, 1-rank)
	if other.JobUID == "" || other.PodUID == "" || root.Pair.Members[1-rank].Status != "running" {
		return nil
	}
	pod, err := findChild(other, pods)
	if err != nil || pod == nil {
		return nil
	}
	peer := podReport(other, pod, at)
	if peer.Node == "" || peer.GPUInterval == nil || (peer.GPUInterval.FinishedAt == nil &&
		(peer.Event != "running" || metadata(pod)["deletionTimestamp"] != nil)) {
		return nil
	}
	return &policy.TrainingPeerGPU{JobUID: other.JobUID, PodUID: peer.PodUID, Node: peer.Node, ObservedAt: at, Interval: *peer.GPUInterval}
}

func exitCode(termination obj) (int, bool) {
	n, ok := termination["exitCode"].(float64)
	if !ok || n < 0 || n > 255 || n != float64(int(n)) {
		return 0, false
	}
	return int(n), true
}

func allowedFailure(msg string) bool {
	switch msg {
	case "checkpoint_missing", "checkpoint_ambiguous", "checkpoint_invalid", "checkpoint_changed", "resume_project_changed",
		"bad_path", "unsafe_file", "project_changed", "project_too_large", "script_missing",
		"script_empty", "script_syntax", "script_check_failed", "requirements_missing", "bad_requirements",
		"incompatible_base", "dependency_failed", "directory_missing", "storage_full", "output_exists", "storage_error":
		return true
	}
	return false
}
