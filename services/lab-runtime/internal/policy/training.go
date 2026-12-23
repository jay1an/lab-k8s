package policy

import (
	"context"
	"encoding/json"
	"net/http"
	"time"
)

// TrainingPlan comes only from the internal, role-restricted listener.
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
type TrainingPlan struct {
	ID       string       `json:"id"`
	Owner    string       `json:"owner"`
	Spec     TrainingSpec `json:"spec"`
	Phase    string       `json:"phase"`
	Status   string       `json:"status"`
	UID      int          `json:"uid"`
	Volume   string       `json:"volume"`
	Contract string       `json:"contract"`
	Claims   []string     `json:"claims"`
	JobUID   string       `json:"job_uid"`
	PodUID   string       `json:"pod_uid"`
	Deadline time.Time    `json:"deadline"`
	Seconds  int          `json:"phase_seconds"`
}
type TrainingReport struct {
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
