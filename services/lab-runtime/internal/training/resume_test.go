package training

import (
	"encoding/json"
	"strings"
	"testing"
	"time"

	"lab.internal/training-hardware/resume"
)

func resumedPlan() Plan {
	p := pairPlan()
	p.Spec.Resume = &resume.Request{JobID: "d87d444c-5081-437a-af90-67ae373ad70c", Argument: "--resume"}
	p.Spec.Environment, p.Spec.GPUTypeID = p.Placement.Environment, p.Placement.GPUTypeID
	p.Checkpoint = &resume.Checkpoint{Path: "outputs/last.ckpt", Bytes: 99, SHA256: strings.Repeat("e", 64)}
	return p
}

func TestResumeNarrowReadOnlyMountAndBothMembers(t *testing.T) {
	p := resumedPlan()
	p.PodUID, p.Pair.JobUID, p.Pair.LeaderIP = testPod, peerJob, "172.20.1.31"
	p.Placement.Confirmed = true
	for rank := range 2 {
		plan := forRank(p, rank)
		pod := fixturePod(plan)
		if err := MatchPod(plan, pod, false); err != nil {
			t.Fatal(err)
		}
		container := field(pod, "spec")["containers"].([]any)[0].(obj)
		var selected obj
		for _, raw := range container["volumeMounts"].([]any) {
			m := raw.(obj)
			if strings.HasPrefix(str(m, "mountPath"), "/resume") {
				selected = m
			}
		}
		if selected["mountPath"] != "/resume/last.ckpt" || selected["name"] != "home" || selected["readOnly"] != true ||
			selected["subPath"] != "LabRuns/"+p.Spec.Resume.JobID+"/project/outputs/last.ckpt" {
			t.Fatal("wrong mount", rank, selected)
		}
		selected["readOnly"] = false
		if MatchPod(plan, pod, false) == nil {
			t.Fatal("writable mount")
		}
		selected["readOnly"] = true
		selected["subPath"] = "LabRuns/" + p.Spec.Resume.JobID
		if MatchPod(plan, pod, false) == nil {
			t.Fatal("mounted entire previous run")
		}
	}
	for _, edit := range []func(*Plan){
		func(p *Plan) { p.Spec.Resume = nil },
		func(p *Plan) { p.Spec.Resume.JobID = p.ID },
		func(p *Plan) { p.Checkpoint = nil },
		func(p *Plan) { p.Checkpoint.SHA256 = "" },
		func(p *Plan) { p.Checkpoint.Path = "../key.pt" },
		func(p *Plan) { p.Spec.Resume.Path = "other.pt" },
		func(p *Plan) { p.Spec.GPUTypeID = "" },
		func(p *Plan) { p.Spec.Environment = "" },
	} {
		other := resumedPlan()
		edit(&other)
		if Valid(other) {
			t.Fatal("invalid evidence or unpinned hardware")
		}
	}
}

func TestResumePreparationHandoff(t *testing.T) {
	p := resumedPlan()
	proof := p.Checkpoint
	p.Phase, p.Seconds, p.Status, p.Checkpoint, p.Placement, p.Pair, p.Claims = "prepare", 300, "preparing", nil, nil, nil, nil
	if !Valid(p) {
		t.Fatal("bad resume preflight")
	}
	job, err := Build(p, false)
	if err != nil {
		t.Fatal(err)
	}
	raw, _ := json.Marshal(obj{"contract": p.Contract, "checkpoint": proof})
	report := func(message string) Report {
		term := obj{"exitCode": float64(0), "message": message}
		pod := obj{"status": obj{"phase": "Succeeded", "containerStatuses": []any{obj{"state": obj{"terminated": term}}}}}
		return podReport(p, pod, time.Now())
	}
	for _, bad := range []string{"", p.Contract, strings.Replace(string(raw), p.Contract, strings.Repeat("f", 64), 1), strings.Replace(string(raw), "last.ckpt", "../last.ckpt", 1)} {
		if r := report(bad); r.Event != "failed" || r.Checkpoint != nil {
			t.Fatal("partial data accepted")
		}
	}
	r := report(string(raw))
	if r.Event != "completed" || r.Checkpoint == nil || *r.Checkpoint != *proof {
		t.Fatal(r)
	}
	// The immutable Job must still match once the database contains the receipt.
	p.Status, p.Checkpoint = "stopping", r.Checkpoint
	if err := MatchJob(p, serverJob(job)); err != nil {
		t.Fatal(err)
	}
}
