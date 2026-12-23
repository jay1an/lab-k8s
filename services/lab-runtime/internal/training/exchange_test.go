package training

import (
	"strings"
	"testing"

	"lab.example.org/lab-runtime/internal/policy"
)

func exchangePlan() Plan {
	p := plan()
	p.JobUID = testJob
	p.Spec.ProjectSource = policy.ExchangeSource
	p.Spec.InputSource = policy.ExchangeSource
	p.Spec.Input = p.Spec.Project + "/数据"
	p.Exchange = &policy.TrainingExchangeRef{
		StorageID: strings.Repeat("7", 32), Generation: 8, PVCUID: testPod, VolumeHandle: "pvc-" + testPod,
	}
	return p
}

func TestTrainingExperimentFiles(t *testing.T) {
	for _, tc := range []struct {
		name, phase, project, input string
		paths                       map[string]string
	}{
		{"copy cloud project", "prepare", "exchange", "", map[string]string{"/exchange": "files"}},
		{"inspect cloud input", "prepare", "", "exchange", map[string]string{"/exchange": "files"}},
		{"distinct disks", "train", "", "exchange", map[string]string{"/input": "files/my model/数据"}},
		{"nested aliases", "train", "exchange", "exchange", map[string]string{"/input": "files/my model/数据", "/run/lab/project/数据": "files/my model/数据"}},
		{"no cloud in GPU phase", "train", "exchange", "", map[string]string{}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			p := exchangePlan()
			p.Phase = tc.phase
			if p.Phase == "prepare" {
				p.Seconds, p.Status, p.Claims, p.Contract = 300, "preparing", nil, ""
			}
			p.Spec.ProjectSource, p.Spec.InputSource = tc.project, tc.input
			if !Valid(p) {
				t.Fatal("valid exchange plan rejected")
			}
			pod := fixturePod(p)
			if err := MatchPod(p, pod, false); err != nil {
				t.Fatal(err)
			}
			spec := field(pod, "spec")
			seenVolume := false
			for _, v := range spec["volumes"].([]any) {
				vol := v.(obj)
				if vol["name"] != "exchange" {
					continue
				}
				ref := field(vol, "persistentVolumeClaim")
				if ref["readOnly"] != true || ref["claimName"] != p.Exchange.Claim() {
					t.Fatal("wrong claim")
				}
				seenVolume = true
			}
			if seenVolume != (len(tc.paths) > 0) {
				t.Fatal("extra or missing PVC")
			}
			container := spec["containers"].([]any)[0].(obj)
			for _, v := range container["volumeMounts"].([]any) {
				m := v.(obj)
				if m["name"] != "exchange" {
					continue
				}
				dst := str(m, "mountPath")
				src, ok := tc.paths[dst]
				if !ok || m["readOnly"] != true || m["subPath"] != src {
					t.Fatal("unexpected exchange mount", m)
				}
				delete(tc.paths, dst)
				m["readOnly"] = false
				if MatchPod(p, pod, false) == nil {
					t.Fatal("writable mount accepted")
				}
				m["readOnly"] = true
			}
			if len(tc.paths) != 0 {
				t.Fatal("missing mount", tc.paths)
			}
		})
	}
}
func TestTrainingRejectsUnpinnedExchange(t *testing.T) {
	for i, change := range []func(*Plan){
		func(p *Plan) { p.Exchange = nil },
		func(p *Plan) { p.Exchange.PVCUID = testPVC },
		func(p *Plan) { p.Exchange.VolumeHandle = p.Volume },
		func(p *Plan) { p.Exchange.StorageID = "invalid" },
		func(p *Plan) { p.Exchange.Generation = 0 },
		func(p *Plan) { p.Spec.Input = "" },
		func(p *Plan) { p.Spec.InputSource = "unknown" },
		func(p *Plan) { p.Spec.ProjectSource = "shared" },
		func(p *Plan) { p.Spec.InputSource, p.Spec.ProjectSource = "", "" },
		func(p *Plan) { p.Spec.Input = p.Spec.Project + "/scripts" },
	} {
		p := exchangePlan()
		change(&p)
		if _, err := Build(p, true); err == nil {
			t.Fatalf("accepted mismatch %d", i)
		}
	}
}
