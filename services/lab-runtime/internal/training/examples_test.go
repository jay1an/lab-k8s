package training

import (
	"encoding/base64"
	"encoding/json"
	"testing"

	"lab.example.org/lab-runtime/internal/policy"
)

func TestBuiltInTrainingExample(t *testing.T) {
	for cards, script := range map[int]string{1: "train.py", 2: "train_ddp.py"} {
		p := plan()
		p.Seconds, p.Status, p.Phase, p.Claims = 300, "preparing", "prepare", nil
		p.Spec = policy.TrainingSpec{ProjectSource: "example", Project: "linear", Script: script,
			CPU: 1, MemoryGiB: 2, Minutes: 5}
		p.Spec.Launcher, p.Spec.GPUCount = "python", &cards
		want := linear
		if cards == 2 {
			want, p.Spec.Launcher = linearDDP, "torchrun"
		}
		job, err := Build(p, false)
		if err != nil {
			t.Fatal(err)
		}
		pod := field(field(field(job, "spec"), "template"), "spec")
		container := pod["containers"].([]any)[0].(obj)
		cmd := container["command"].([]any)
		b, err := base64.StdEncoding.DecodeString(cmd[len(cmd)-1].(string))
		var ctrl obj
		if err != nil || json.Unmarshal(b, &ctrl) != nil || want == "" || ctrl["example"] != want {
			t.Fatal("example not from the pinned Runtime bundle")
		}
		if _, gpu := field(field(container, "resources"), "limits")["nvidia.com/gpu"]; gpu {
			t.Fatal("preparation occupies a GPU")
		}
		for _, change := range []func(*Plan){
			func(x *Plan) { x.Spec.Input = "other" },
			func(x *Plan) { x.Spec.Args = []string{"--epochs", "77"} },
			func(x *Plan) { x.Spec.Script = "other.py" },
			func(x *Plan) { x.Spec.Minutes++ },
			func(x *Plan) { x.Spec.Requirements = true },
			func(x *Plan) { x.Spec.Project = "projects/demo" },
			func(x *Plan) { x.Exchange = &policy.TrainingExchangeRef{} },
		} {
			other := p
			change(&other)
			if Valid(other) {
				t.Fatal("accepted modified recipe")
			}
		}
	}
}
