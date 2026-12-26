package training

import (
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/policy"
)

func ddpPlan() Plan {
	p := plan()
	p.JobUID = testJob
	count := 2
	p.Spec.GPUCount = &count
	p.Spec.Launcher = "torchrun"
	p.Spec.MinGPUMemoryGiB = 15
	p.Placement = &policy.TrainingPlacement{
		TrainingProfile: (policy.TrainingSpec{}).Candidates()[0], Node: "lab-t4-01",
		Driver: "580.178.04", DriverCUDA: "13.0", ObservedAt: time.Now(),
	}
	return p
}

func TestTrainingDoublePlacement(t *testing.T) {
	p := ddpPlan()
	job, err := Build(p, false)
	if err != nil {
		t.Fatal(err)
	}
	if field(job, "spec")["parallelism"] != float64(1) {
		t.Fatal("must be one Pod")
	}
	pod := fixturePod(p)
	ps := field(pod, "spec")
	if field(ps, "nodeSelector")["kubernetes.io/hostname"] != p.Placement.Node || ps["nodeName"] != nil {
		t.Fatal("must let scheduler place work")
	}
	resources := field(ps["containers"].([]any)[0].(obj), "resources")
	for _, k := range []string{"requests", "limits"} {
		if field(resources, k)["nvidia.com/gpu"] != "2" {
			t.Fatal(resources)
		}
	}
	if err := MatchPod(p, pod, false); err != nil {
		t.Fatal(err)
	}
	p.Placement.Confirmed = true
	ps["nodeName"] = p.Placement.Node
	if err := MatchPod(p, pod, true); err != nil {
		t.Fatal(err)
	}
	ps["nodeName"] = "lab-t4-02"
	if MatchPod(p, pod, true) == nil {
		t.Fatal("wrong scheduled node")
	}
	ps["nodeName"] = p.Placement.Node
	field(resources, "limits")["nvidia.com/gpu"] = "1"
	if MatchPod(p, pod, true) == nil {
		t.Fatal("changed card count")
	}

	p.Phase, p.Status, p.Claims, p.Seconds, p.Placement = "prepare", "preparing", nil, 300, nil
	if !Valid(p) {
		t.Fatal("preparation rejected")
	}
	prep := field(fixturePod(p), "spec")
	requests := field(field(prep["containers"].([]any)[0].(obj), "resources"), "requests")
	if requests["nvidia.com/gpu"] != nil || field(prep, "nodeSelector")["kubernetes.io/hostname"] != nil {
		t.Fatal("GPU requested during prepare")
	}
}

func TestTrainingRejectsUnverifiedHardware(t *testing.T) {
	for _, mutate := range []func(*Plan){
		func(p *Plan) { p.Placement = nil },
		func(p *Plan) { p.Placement.ImageDigest = "different" },
		func(p *Plan) { p.Placement.Node = "other/node" },
		func(p *Plan) { p.Placement.DriverCUDA = "12.7" },
		func(p *Plan) { p.Placement.CUDA = "13.0" },
		func(p *Plan) { p.Placement.NodeModel = "different" },
		func(p *Plan) { p.Spec.Launcher = "other" },
		func(p *Plan) { p.Spec.GPUTypeID = "different" },
		func(p *Plan) { p.Spec.GPUTier = "premium" },
		func(p *Plan) { p.Spec.MinGPUMemoryGiB = 16 },
		func(p *Plan) { p.Spec.Environment = "local" },
		func(p *Plan) { *p.Spec.GPUCount = 0 },
		func(p *Plan) { *p.Spec.GPUCount = 1 },
		func(p *Plan) { *p.Spec.GPUCount = 3 },
		func(p *Plan) { p.Spec.GPUCount = nil },
	} {
		p := ddpPlan()
		mutate(&p)
		if Valid(p) {
			t.Fatalf("unexpected plan %+v", p)
		}
	}
}
