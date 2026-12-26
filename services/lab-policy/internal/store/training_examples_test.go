package store_test

import (
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
)

func TestExampleUsesOwnHomeAndRegularGPUAllowance(t *testing.T) {
	x := training(t)
	x.hardware(2)
	x.spec.ProjectSource, x.spec.Project, x.spec.Script, x.spec.Minutes = "example", "linear", "train_ddp.py", 5
	if err := x.spec.Validate(); err != nil {
		t.Fatal(err)
	}
	if _, err := x.st.SubmitTraining(x.ctx, x.owner, uuid.New(), x.spec, x.now); err == nil {
		t.Fatal("example bypassed single GPU limit")
	}
	x.hardware(1)
	x.spec.Script, x.spec.Launcher = "train.py", "python"
	for _, spec := range []string{"other.py", "train_ddp.py"} {
		other := x.spec
		other.Script = spec
		if other.Validate() == nil {
			t.Fatal("unexpected entry point")
		}
	}
	other := x.spec
	other.InputSource, other.Input = "exchange", "data"
	if other.Validate() == nil {
		t.Fatal("accepted student input for a built-in example")
	}
	x.queue()
	x.observe([]int{0, 0}, nil)
	p := x.poll("starting")
	if p.Exchange != nil || len(p.Claims) != 0 || p.Spec.ProjectSource != "example" || p.Spec.Script != "train.py" || p.Owner != x.owner {
		t.Fatal("example should use only its private directory")
	}
	x.balance(1000, 1, 3)
	if p.PhaseSeconds != 300 {
		t.Fatalf("unexpected length %d", p.PhaseSeconds)
	}
	j, err := x.st.CancelTraining(x.ctx, x.owner, x.id, x.now)
	x.check(err)
	if j.Status != "stopping" {
		t.Fatal(j)
	}
	x.balance(1000, 1, 3)
	x.report(model.TrainingReport{Event: "retired", Phase: "train"})
	x.balance(0, 0, 4)
}
