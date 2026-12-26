package model

import (
	_ "embed"
	"encoding/json"
	"slices"
)

// StudentGPUChoice describes a standing account permission. StandardCards and
// MaxMinutes apply only to a training-only account. A job's actual card count
// and node compatibility are checked separately at submission and placement.
type StudentGPUChoice struct {
	GPUs          int    `json:"gpus"`
	Training      string `json:"training,omitempty"`
	StandardCards int    `json:"standard_cards,omitempty"`
	MaxMinutes    int    `json:"max_minutes,omitempty"`
	DefaultFor    string `json:"default_for,omitempty"`
}

type StudentAccessCatalog struct {
	MaxAdvisors int                `json:"max_advisors"`
	GPUChoices  []StudentGPUChoice `json:"gpu_choices"`
}

//go:embed student_access.json
var studentAccessSource []byte

var studentAccess = func() StudentAccessCatalog {
	var catalog StudentAccessCatalog
	if err := json.Unmarshal(studentAccessSource, &catalog); err != nil {
		panic(err)
	}
	return catalog
}()

func StudentCapabilities() StudentAccessCatalog {
	return StudentAccessCatalog{studentAccess.MaxAdvisors, slices.Clone(studentAccess.GPUChoices)}
}

func MaxStudentAdvisors() int { return studentAccess.MaxAdvisors }

func StudentChoice(cards int, mode string) (StudentGPUChoice, bool) {
	for _, choice := range studentAccess.GPUChoices {
		if choice.GPUs == cards && choice.Training == mode {
			return choice, true
		}
	}
	return StudentGPUChoice{}, false
}

// A nil allowance retains the shared workspace budget for existing accounts.
func JobAllowance(mode string) *TrainingAllowance {
	choice, ok := StudentChoice(0, mode)
	if mode == "" || !ok {
		return nil
	}
	return &TrainingAllowance{StandardCards: choice.StandardCards, MaxMinutes: choice.MaxMinutes}
}

func (c StudentGPUChoice) CanTrain() bool { return c.GPUs > 0 || c.Training != "" }

func (c StudentGPUChoice) Reduces(previous StudentGPUChoice) bool {
	if c.GPUs != previous.GPUs {
		return c.GPUs < previous.GPUs
	}
	return previous.CanTrain() && !c.CanTrain() ||
		c.StandardCards < previous.StandardCards || c.MaxMinutes < previous.MaxMinutes
}
