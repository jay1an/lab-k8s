package store

import (
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
)

func TestTrainingPublicInputAccess(t *testing.T) {
	owner := uuid.New()
	scope := TrainingScope{Claims: map[uuid.UUID][]string{owner: {"datasets"}}}
	spec := model.TrainingSpec{Project: "demo/入口.py", SingleFile: true, Script: "入口.py", InputSource: "datasets", Input: "猫和狗/train", CPU: 1, MemoryGiB: 2, Minutes: 5}
	if err := spec.Validate(); err != nil {
		t.Fatal(err)
	}
	if !scope.InputAllowed(owner, spec) || scope.InputAllowed(uuid.New(), spec) || spec.UsesExchange() {
		t.Fatal("wrong library or owner")
	}
	spec.InputSource = "models"
	if scope.InputAllowed(owner, spec) || spec.Validate() != nil {
		t.Fatal("model grant")
	}
	spec.InputSource = "archive"
	if spec.Validate() == nil {
		t.Fatal("unknown library")
	}
	spec.InputSource = "datasets"
	spec.Input = ""
	if spec.Validate() == nil {
		t.Fatal("empty input")
	}
	spec.Input = "../bad"
	if spec.Validate() == nil {
		t.Fatal("invalid path")
	}
	spec.Input = "."
	if spec.Validate() != nil || !scope.InputAllowed(owner, spec) || scope.InputAllowed(uuid.New(), spec) {
		t.Fatal("library root requires the specific owner's grant")
	}
	for _, source := range []string{"", "exchange", "archive"} {
		spec.InputSource = source
		if spec.Validate() == nil {
			t.Fatal("unexpected whole drive")
		}
	}
	spec.Input, spec.InputSource = "", ""
	spec.ProjectSource = "exchange"
	if !spec.UsesExchange() || spec.Validate() != nil {
		t.Fatal("exchange file")
	}
	spec.Requirements = true
	if spec.Validate() == nil {
		t.Fatal("sibling requirements")
	}
	spec.Requirements = false
	spec.Script = "train.py"
	if spec.Validate() == nil {
		t.Fatal("second script")
	}
}
