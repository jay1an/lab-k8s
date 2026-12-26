package policy

import (
	"context"
	"encoding/json"
	"net/http"
	"time"
)

const ExchangeSource = "exchange"
const ExampleSource = "example"

type TrainingSpec struct {
	ProjectSource   string   `json:"project_source,omitempty"`
	InputSource     string   `json:"input_source,omitempty"`
	Project         string   `json:"project"`
	Script          string   `json:"script"`
	Args            []string `json:"args"`
	Input           string   `json:"input,omitempty"`
	Requirements    bool     `json:"requirements,omitempty"`
	Minutes         int      `json:"minutes"`
	CPU             int      `json:"cpu"`
	MemoryGiB       int      `json:"memory_gib"`
	GPUCount        *int     `json:"gpu_count,omitempty"`
	GPUTypeID       string   `json:"gpu_type_id,omitempty"`
	GPUTier         string   `json:"gpu_tier,omitempty"`
	MinGPUMemoryGiB int      `json:"min_gpu_memory_gib,omitempty"`
	Environment     string   `json:"environment,omitempty"`
	Launcher        string   `json:"launcher,omitempty"`
}

func (s TrainingSpec) Cards() int {
	if s.GPUCount == nil {
		return 1
	}
	return *s.GPUCount
}

type TrainingProfile struct {
	GPUTypeID   string `json:"gpu_type_id"`
	GPUTier     string `json:"gpu_tier"`
	Product     string `json:"product"`
	NodeModel   string `json:"node_model"`
	Compute     string `json:"compute_capability"`
	NominalGiB  int    `json:"nominal_memory_gib"`
	VisibleMiB  int    `json:"visible_memory_mib"`
	MaxCards    int    `json:"max_cards"`
	Environment string `json:"environment"`
	ImageDigest string `json:"image_digest"`
	Python      string `json:"python"`
	Torch       string `json:"pytorch"`
	CUDA        string `json:"cuda"`
	CuDNN       string `json:"cudnn"`
}

type TrainingPlacement struct {
	TrainingProfile
	Node       string    `json:"node"`
	Driver     string    `json:"driver"`
	DriverCUDA string    `json:"driver_cuda"`
	ObservedAt time.Time `json:"observed_at"`
	Confirmed  bool      `json:"confirmed"`
}

type TrainingExchangeRef struct {
	StorageID    string `json:"storage_id"`
	Generation   int64  `json:"generation"`
	PVCUID       string `json:"pvc_uid"`
	VolumeHandle string `json:"volume_handle"`
}

func (ref TrainingExchangeRef) Claim() string { return "exchange-" + ref.StorageID }

// TrainingPlan comes only from the internal, role-restricted listener.
type TrainingPlan struct {
	Placement *TrainingPlacement   `json:"placement,omitempty"`
	Exchange  *TrainingExchangeRef `json:"exchange,omitempty"`
	ID        string               `json:"id"`
	Owner     string               `json:"owner"`
	Spec      TrainingSpec         `json:"spec"`
	Phase     string               `json:"phase"`
	Status    string               `json:"status"`
	UID       int                  `json:"uid"`
	Volume    string               `json:"volume"`
	Contract  string               `json:"contract"`
	Claims    []string             `json:"claims"`
	JobUID    string               `json:"job_uid"`
	PodUID    string               `json:"pod_uid"`
	Deadline  time.Time            `json:"deadline"`
	Seconds   int                  `json:"phase_seconds"`
}
type TrainingReport struct {
	Node     string `json:"node,omitempty"`
	Phase    string `json:"phase"`
	Event    string `json:"event"`
	JobUID   string `json:"job_uid,omitempty"`
	PodUID   string `json:"pod_uid,omitempty"`
	Contract string `json:"contract,omitempty"`
	Reason   string `json:"reason,omitempty"`
	ExitCode *int   `json:"exit_code,omitempty"`
	LogTail  string `json:"log_tail,omitempty"`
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
