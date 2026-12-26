package training

import (
	_ "embed"

	"lab.example.org/lab-runtime/internal/policy"
)

// The portal uses the very same files for the download links. Only the
// trusted CPU copier receives the script. No directory is taken from Home.
//
//go:embed examples/train.py
var linear string

//go:embed examples/train_ddp.py
var linearDDP string

func validExample(s policy.TrainingSpec) bool {
	if s.Project != "linear" || s.GPUCount == nil || s.Input != "" || s.InputSource != "" ||
		s.Requirements || len(s.Args) != 0 || s.Minutes != 5 || s.CPU != 1 || s.MemoryGiB != 2 {
		return false
	}
	return (s.Cards() == 1 && s.Script == "train.py" && s.Launcher == "python") ||
		(s.Cards() == 2 && s.Script == "train_ddp.py" && s.Launcher == "torchrun")
}

// Called only after Valid proves the entire recipe matches.
func exampleScript(s policy.TrainingSpec) string {
	if s.Cards() == 2 {
		return linearDDP
	}
	return linear
}
