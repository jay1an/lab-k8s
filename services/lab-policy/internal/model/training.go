package model

import (
	"github.com/google/uuid"
	"regexp"
	"strings"
	"time"
	"unicode"
	"unicode/utf8"
)

const TrainingGPU = "tesla-t4-16gb"

type TrainingSpec struct {
	Project      string   `json:"project"`
	Script       string   `json:"script"`
	Args         []string `json:"args"`
	Input        string   `json:"input,omitempty"`
	Requirements bool     `json:"requirements,omitempty"`
	Minutes      int      `json:"minutes"`
	CPU          int      `json:"cpu"`
	MemoryGiB    int      `json:"memory_gib"`
}

func trainingPath(value string) bool {
	if len(value) == 0 || len(value) > 384 || strings.TrimSpace(value) != value || !utf8.ValidString(value) ||
		strings.ContainsAny(value, "\\:") || strings.IndexFunc(value, unicode.IsControl) != -1 {
		return false
	}
	parts := strings.Split(value, "/")
	if len(parts) > 12 || strings.EqualFold(parts[0], "LabRuns") {
		return false
	}
	for _, name := range parts {
		if len(name) == 0 || len(name) > 160 || strings.TrimSpace(name) != name || strings.ContainsAny(name[:1], ".-~") {
			return false
		}
	}
	return true
}

var privateArg = regexp.MustCompile(`(?i)(^|[-_.])(password|passwd|token|secret|api[-_]?key|access[-_]?key|private[-_]?key)($|[=:])`)

func (s TrainingSpec) Validate() *Error {
	if !trainingPath(s.Project) || !trainingPath(s.Script) || !strings.HasSuffix(s.Script, ".py") ||
		(s.Input != "" && !trainingPath(s.Input)) {
		return NewError(CodeValidationFailed, "use a project folder, Python script and optional input folder relative to Home").WithDetail("reason", "training_path")
	}
	if s.Minutes < 1 || s.Minutes > 1440 || s.CPU < 1 || s.CPU > 8 || s.MemoryGiB < 2 || s.MemoryGiB > 32 {
		return NewError(CodeValidationFailed, "invalid training duration, CPU or memory").WithDetail("reason", "training_limits")
	}
	n := 0
	valid := len(s.Args) <= 64
	for _, v := range s.Args {
		n += len(v)
		if len(v) > 512 || !utf8.ValidString(v) || strings.IndexFunc(v, unicode.IsControl) != -1 || privateArg.MatchString(v) {
			valid = false
		}
	}
	if !valid || n > 4096 {
		return NewError(CodeValidationFailed, "invalid arguments or credential flags").WithDetail("reason", "training_args")
	}
	return nil
}

func (s TrainingSpec) Resources(phase string) Spec {
	if phase == "prepare" {
		return Spec{CPUMillicores: 500, MemoryBytes: 512 << 20}
	}
	return Spec{CPUMillicores: int64(s.CPU) * 1000, MemoryBytes: int64(s.MemoryGiB) << 30, GPUStandard: 1, GPUTypeID: TrainingGPU}
}

type TrainingJob struct {
	ID         uuid.UUID    `json:"id"`
	Spec       TrainingSpec `json:"spec"`
	Status     string       `json:"status"`
	Reason     string       `json:"reason,omitempty"`
	Output     string       `json:"output"`
	CreatedAt  time.Time    `json:"created_at"`
	UpdatedAt  time.Time    `json:"updated_at"`
	StartedAt  *time.Time   `json:"started_at,omitempty"`
	FinishedAt *time.Time   `json:"finished_at,omitempty"`
	Deadline   *time.Time   `json:"deadline,omitempty"`
	ExitCode   *int         `json:"exit_code,omitempty"`
	LogTail    string       `json:"log_tail,omitempty"`
}

// Only the authenticated Runtime sees the immutable execution contract.
type TrainingPlan struct {
	TrainingJob
	Owner        uuid.UUID  `json:"owner"`
	UID          int        `json:"uid"`
	Volume       string     `json:"volume"`
	Phase        string     `json:"phase"`
	Outcome      string     `json:"outcome,omitempty"`
	JobUID       *uuid.UUID `json:"job_uid,omitempty"`
	PodUID       *uuid.UUID `json:"pod_uid,omitempty"`
	GrantID      *uuid.UUID `json:"-"`
	Extra        int        `json:"-"`
	Contract     string     `json:"contract,omitempty"`
	Claims       []string   `json:"claims"`
	PhaseSeconds int        `json:"phase_seconds"`
	ReadyAt      *time.Time `json:"-"`
	// Only for the local caller of ReportTraining, never persisted or sent.
	GPUPodChanged bool `json:"-"`
}

type TrainingReport struct {
	Phase    string     `json:"phase"`
	Event    string     `json:"event"`
	JobUID   *uuid.UUID `json:"job_uid,omitempty"`
	PodUID   *uuid.UUID `json:"pod_uid,omitempty"`
	Contract string     `json:"contract,omitempty"`
	Reason   string     `json:"reason,omitempty"`
	ExitCode *int       `json:"exit_code,omitempty"`
	LogTail  string     `json:"log_tail,omitempty"`
}
