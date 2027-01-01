// Exercise the actual plans emitted by Policy, including the image selected
// before GPUs are requested. No Job is sent to a Kubernetes cluster.
package training

import (
	"encoding/json"
	"os"
	"strings"
	"testing"
)

func TestTrainingExpansion(t *testing.T) {
	for _, phase := range []string{"prepare", "train", "pair", "peer"} {
		raw, err := os.ReadFile(os.Getenv("LAB_FIXTURE_PLANS") + "/" + phase + ".json")
		if err != nil {
			t.Fatal(err)
		}
		var p Plan
		if err = json.Unmarshal(raw, &p); err != nil {
			t.Fatal(err)
		}
		if phase == "pair" {
			if _, err := Build(forRank(p, 1), true); err == nil {
				t.Fatal("peer started without rendezvous address")
			}
		}
		if phase == "peer" {
			p = forRank(p, 1)
		}
		job, err := Build(p, true)
		if err != nil {
			t.Fatal(phase, err)
		}
		ps := field(field(field(job, "spec"), "template"), "spec")
		container := ps["containers"].([]any)[0].(obj)
		selectors := field(ps, "nodeSelector")
		if container["image"] != "lab.local/gpu-dev@sha256:"+strings.Repeat("e", 64) ||
			container["imagePullPolicy"] != "Never" || selectors["lab.example/gpu-model"] != "Fixture-80" {
			t.Fatal("image or model drift")
		}
		for _, kind := range []string{"requests", "limits"} {
			cards := field(field(container, "resources"), kind)["nvidia.com/gpu"]
			host := selectors["kubernetes.io/hostname"]
			if phase == "prepare" && (cards != nil || host != nil) ||
				phase == "train" && (cards != "8" || host != "lab-eight-02") ||
				phase == "pair" && (cards != "4" || host != "lab-eight-01") ||
				phase == "peer" && (cards != "4" || host != "lab-eight-02") {
				t.Fatal(phase, kind, cards, host)
			}
		}
		if phase != "prepare" {
			p.Placement.ImageDigest = "sha256:" + strings.Repeat("d", 64)
			if _, err = Build(p, true); err == nil {
				t.Fatal("untrusted image")
			}
		}
	}
}
