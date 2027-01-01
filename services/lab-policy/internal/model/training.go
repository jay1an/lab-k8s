package model

import (
	"path"
	"regexp"
	"strings"
	"time"
	"unicode"
	"unicode/utf8"

	"github.com/google/uuid"
	"lab.internal/training-hardware"
	"lab.internal/training-hardware/resume"
)

const TrainingGrant = "training"

const TrainingExchange = "exchange"
const TrainingExample = "example"

// Nil preserves the shared workspace budget for existing accounts.
type TrainingAllowance struct {
	StandardCards int `json:"standard_cards"`
	MaxMinutes    int `json:"max_minutes"`
}

type TrainingSpec struct {
	Resume *resume.Request `json:"resume,omitempty"`
	// Only this single-use approval may be consumed. A regular submission
	// never inherits a grant issued later, even while waiting in the queue.
	ApprovalID *uuid.UUID `json:"training_grant_id,omitempty"`
	// An omitted source keeps the original Home-relative API.
	ProjectSource string   `json:"project_source,omitempty"`
	InputSource   string   `json:"input_source,omitempty"`
	Project       string   `json:"project"`
	SingleFile    bool     `json:"single_file,omitempty"`
	Script        string   `json:"script"`
	Args          []string `json:"args"`
	Input         string   `json:"input,omitempty"`
	Requirements  bool     `json:"requirements,omitempty"`
	Minutes       int      `json:"minutes"`
	CPU           int      `json:"cpu"`
	MemoryGiB     int      `json:"memory_gib"`
	// Hardware constraints only. Users never supply nodes, selectors or images.
	hardware.Request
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

func (s TrainingSpec) UsesExchange() bool {
	return s.ProjectSource == TrainingExchange || s.InputSource == TrainingExchange
}

// PublicInput is the only read-only library needed during CPU preparation.
// Its name must still be checked against the owner's approved claims.
func (s TrainingSpec) PublicInput() bool {
	return s.InputSource == "datasets" || s.InputSource == "models"
}

// An example is a named recipe from the fixed Runtime release. It is not
// a user-supplied file, URL or alternate source of storage privileges.
func (s TrainingSpec) validExample() bool {
	if s.SingleFile || s.Project != "linear" || len(s.Args) != 0 || s.Input != "" ||
		s.InputSource != "" || s.Requirements || s.Minutes != 5 {
		return false
	}
	return s.ValidLinearExample(s.Script, s.CPU, s.MemoryGiB)
}

func (s TrainingSpec) Validate() *Error {
	if r := s.Resume; r != nil && (!r.Valid(s.Args) || (s.ProjectSource == TrainingExample && (r.Argument != "--resume" || r.Path != ""))) {
		return NewError(CodeValidationFailed, "invalid checkpoint request").WithDetail("reason", "training_resume_invalid")
	}
	if s.ApprovalID != nil && *s.ApprovalID == uuid.Nil {
		return NewError(CodeValidationFailed, "invalid training approval")
	}
	if s.ProjectSource == TrainingExample && !s.validExample() {
		return NewError(CodeValidationFailed, "invalid built-in training example").WithDetail("reason", "training_example")
	}
	if (s.ProjectSource != "" && s.ProjectSource != TrainingExchange && s.ProjectSource != TrainingExample) ||
		(s.InputSource != "" && (s.Input == "" || s.InputSource != TrainingExchange && !s.PublicInput())) {
		return NewError(CodeValidationFailed, "invalid file source").WithDetail("reason", "training_source")
	}
	// "." selects the root of an explicitly authorized library only. It
	// never denotes the whole personal disk or a server filesystem path.
	libraryRoot := s.PublicInput() && s.Input == "."
	if !trainingPath(s.Project) || !trainingPath(s.Script) || !strings.HasSuffix(s.Script, ".py") ||
		(s.Input != "" && !libraryRoot && !trainingPath(s.Input)) {
		return NewError(CodeValidationFailed, "use relative paths for the project, Python script and optional input").WithDetail("reason", "training_path")
	}
	if s.SingleFile && (s.Script != path.Base(s.Project) || s.Requirements ||
		s.ProjectSource == s.InputSource && (s.Input == s.Project || strings.HasPrefix(s.Input, s.Project+"/"))) {
		return NewError(CodeValidationFailed, "select one Python file without sibling files").WithDetail("reason", "training_single_file")
	}
	if s.ProjectSource == s.InputSource && strings.HasPrefix(s.Input, s.Project+"/") {
		script := s.Project + "/" + s.Script
		if script == s.Input || strings.HasPrefix(script, s.Input+"/") {
			return NewError(CodeValidationFailed, "the input cannot contain the script").WithDetail("reason", "training_input_overlaps_script")
		}
	}
	if s.Minutes < 1 || s.Minutes > 1440 || !s.ValidBudget(s.CPU, s.MemoryGiB) {
		return NewError(CodeValidationFailed, "invalid training duration, CPU or memory").WithDetail("reason", "training_limits")
	}
	if len(s.Candidates()) == 0 {
		return NewError(CodeValidationFailed, "no compatible training configuration").WithDetail("reason", "training_hardware")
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
	profiles := s.Candidates()
	if len(profiles) == 0 {
		return Spec{}
	}
	return s.Charge(profiles[0])
}

type TrainingNodeLog struct {
	Node    string `json:"node"`
	LogTail string `json:"log_tail"`
}

// QueueShortfall compares one compatible machine or certified group with
// the requested shape. It never identifies another user or reserves capacity.
type QueueShortfall struct {
	Cards     int `json:"cards"`
	CPU       int `json:"cpu"`
	MemoryGiB int `json:"memory_gib"`
}

type TrainingJob struct {
	FileState         string             `json:"file_state,omitempty"`
	CanResume         bool               `json:"can_resume,omitempty"`
	Checkpoint        *resume.Checkpoint `json:"checkpoint,omitempty"`
	Placement         *TrainingPlacement `json:"placement,omitempty"`
	ID                uuid.UUID          `json:"id"`
	Spec              TrainingSpec       `json:"spec"`
	Status            string             `json:"status"`
	Reason            string             `json:"reason,omitempty"`
	Output            string             `json:"output"`
	CreatedAt         time.Time          `json:"created_at"`
	UpdatedAt         time.Time          `json:"updated_at"`
	QueuedAt          *time.Time         `json:"queued_at,omitempty"`
	QueueExpiresAt    *time.Time         `json:"queue_expires_at,omitempty"`
	ApprovalExpiresAt *time.Time         `json:"approval_expires_at,omitempty"`
	QueueShortfall    *QueueShortfall    `json:"queue_shortfall,omitempty"`
	StartedAt         *time.Time         `json:"started_at,omitempty"`
	FinishedAt        *time.Time         `json:"finished_at,omitempty"`
	Deadline          *time.Time         `json:"deadline,omitempty"`
	ExitCode          *int               `json:"exit_code,omitempty"`
	LogTail           string             `json:"log_tail,omitempty"`
	// Only GET by ID includes the separate streams. Never parse host
	// boundaries from user-controlled output in the combined tail.
	NodeLogs []TrainingNodeLog `json:"node_logs,omitempty"`
}

// TrainingExchangeRef is captured by Policy, never accepted in a public
// request or returned in job history. No Nextcloud credentials are needed.
type TrainingExchangeRef struct {
	StorageID    string `json:"storage_id"`
	Generation   int64  `json:"generation"`
	PVCUID       string `json:"pvc_uid"`
	VolumeHandle string `json:"volume_handle"`
}

// Only the authenticated Runtime sees the immutable execution contract.
type TrainingPlan struct {
	SnapshotVersion int           `json:"-"`
	Pair            *TrainingPair `json:"pair,omitempty"`
	RetainedPin     string        `json:"retained_pin,omitempty"`
	TrainingJob
	Exchange     *TrainingExchangeRef `json:"exchange,omitempty"`
	Owner        uuid.UUID            `json:"owner"`
	UID          int                  `json:"uid"`
	Volume       string               `json:"volume"`
	Phase        string               `json:"phase"`
	Outcome      string               `json:"outcome,omitempty"`
	JobUID       *uuid.UUID           `json:"job_uid,omitempty"`
	PodUID       *uuid.UUID           `json:"pod_uid,omitempty"`
	GrantID      *uuid.UUID           `json:"-"`
	Extra        int                  `json:"-"`
	Contract     string               `json:"contract,omitempty"`
	Claims       []string             `json:"claims"`
	PhaseSeconds int                  `json:"phase_seconds"`
	ReadyAt      *time.Time           `json:"-"`
	// Only for the local caller of ReportTraining, never persisted or sent.
	GPUPodChanged bool `json:"-"`
}

// GPUInterval is optional Runtime evidence from the actual GPU container.
type GPUInterval struct {
	StartedAt  time.Time  `json:"started_at"`
	FinishedAt *time.Time `json:"finished_at,omitempty"`
}

// TrainingPeerGPU is optional evidence, never a lifecycle event. It is
// drawn from the same namespace snapshot as a failed training container.
type TrainingPeerGPU struct {
	JobUID     string      `json:"job_uid"`
	PodUID     string      `json:"pod_uid"`
	Node       string      `json:"node"`
	ObservedAt time.Time   `json:"observed_at"`
	Interval   GPUInterval `json:"interval"`
}

type TrainingReport struct {
	Checkpoint  *resume.Checkpoint `json:"checkpoint,omitempty"`
	PeerGPU     *TrainingPeerGPU   `json:"peer_gpu,omitempty"`
	NodeRank    int                `json:"node_rank,omitempty"`
	LeaderIP    string             `json:"leader_ip,omitempty"`
	GPUInterval *GPUInterval       `json:"gpu_interval,omitempty"`
	Node        string             `json:"node,omitempty"`
	Phase       string             `json:"phase"`
	Event       string             `json:"event"`
	JobUID      *uuid.UUID         `json:"job_uid,omitempty"`
	PodUID      *uuid.UUID         `json:"pod_uid,omitempty"`
	Contract    string             `json:"contract,omitempty"`
	Reason      string             `json:"reason,omitempty"`
	ExitCode    *int               `json:"exit_code,omitempty"`
	LogTail     string             `json:"log_tail,omitempty"`
}
