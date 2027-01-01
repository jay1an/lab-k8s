package policy

import (
	"context"
	"encoding/json"
	"net/http"
	"time"

	"lab.internal/training-hardware"
	"lab.internal/training-hardware/resume"
)

const ExchangeSource = "exchange"
const ExampleSource = "example"

type TrainingSpec struct {
	Resume        *resume.Request `json:"resume,omitempty"`
	ProjectSource string          `json:"project_source,omitempty"`
	InputSource   string          `json:"input_source,omitempty"`
	Project       string          `json:"project"`
	SingleFile    bool            `json:"single_file,omitempty"`
	Script        string          `json:"script"`
	Args          []string        `json:"args"`
	Input         string          `json:"input,omitempty"`
	Requirements  bool            `json:"requirements,omitempty"`
	Minutes       int             `json:"minutes"`
	CPU           int             `json:"cpu"`
	MemoryGiB     int             `json:"memory_gib"`
	hardware.Request
}

func (s TrainingSpec) PublicInput() bool {
	return s.InputSource == "datasets" || s.InputSource == "models"
}

type TrainingProfile = hardware.TrainingProfile
type TrainingPlacement = hardware.TrainingPlacement

type TrainingExchangeRef struct {
	StorageID    string `json:"storage_id"`
	Generation   int64  `json:"generation"`
	PVCUID       string `json:"pvc_uid"`
	VolumeHandle string `json:"volume_handle"`
}

func (ref TrainingExchangeRef) Claim() string { return "exchange-" + ref.StorageID }

// TrainingPlan comes only from the internal, role-restricted listener.
type TrainingPair struct {
	LeaderIP string `json:"leader_ip,omitempty"`
	JobUID   string `json:"job_uid,omitempty"`
	PodUID   string `json:"pod_uid,omitempty"`
	Members  [2]struct {
		Status  string `json:"status,omitempty"`
		LogTail string `json:"log_tail,omitempty"`
	} `json:"members"`
}

type TrainingPlan struct {
	Checkpoint *resume.Checkpoint `json:"checkpoint,omitempty"`
	// Local projection. Policy always sends the complete group.
	NodeRank    int                  `json:"-"`
	Pair        *TrainingPair        `json:"pair,omitempty"`
	RetainedPin string               `json:"retained_pin,omitempty"`
	Placement   *TrainingPlacement   `json:"placement,omitempty"`
	Exchange    *TrainingExchangeRef `json:"exchange,omitempty"`
	ID          string               `json:"id"`
	Owner       string               `json:"owner"`
	Spec        TrainingSpec         `json:"spec"`
	Phase       string               `json:"phase"`
	Status      string               `json:"status"`
	UID         int                  `json:"uid"`
	Volume      string               `json:"volume"`
	Contract    string               `json:"contract"`
	Claims      []string             `json:"claims"`
	JobUID      string               `json:"job_uid"`
	PodUID      string               `json:"pod_uid"`
	Deadline    time.Time            `json:"deadline"`
	Seconds     int                  `json:"phase_seconds"`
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
	JobUID      string             `json:"job_uid,omitempty"`
	PodUID      string             `json:"pod_uid,omitempty"`
	Contract    string             `json:"contract,omitempty"`
	Reason      string             `json:"reason,omitempty"`
	ExitCode    *int               `json:"exit_code,omitempty"`
	LogTail     string             `json:"log_tail,omitempty"`
}

func (c *Client) PollTraining(ctx context.Context) ([]TrainingPlan, error) {
	var result struct {
		Items []TrainingPlan `json:"items"`
	}
	_, err := c.do(ctx, http.MethodPost, "/internal/v1/training/poll", []byte("{}"), &result)
	return result.Items, err
}
func (c *Client) TrainingPlan(ctx context.Context, id string) (TrainingPlan, error) {
	var p TrainingPlan
	_, err := c.do(ctx, http.MethodGet, "/internal/v1/training/jobs/"+id, nil, &p)
	return p, err
}
func (c *Client) ReportTraining(ctx context.Context, id string, r TrainingReport) (TrainingPlan, error) {
	var p TrainingPlan
	body, err := json.Marshal(r)
	if err != nil {
		return p, err
	}
	_, err = c.do(ctx, http.MethodPost, "/internal/v1/training/jobs/"+id+"/report", body, &p)
	return p, err
}
