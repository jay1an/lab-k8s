package policy

import (
	"context"
	"encoding/json"
	"net/http"
	"time"
)

// NamespaceStatus is one row of the NamespaceReady report.
type NamespaceStatus struct {
	UserID    string `json:"user_id"`
	Namespace string `json:"namespace"`
	Tier      string `json:"tier,omitempty"`
	Suspended bool   `json:"suspended,omitempty"`
	Ready     bool   `json:"ready"`
	Applied   int    `json:"applied"`
	Revision  int64  `json:"revision,omitempty"`
	Message   string `json:"message,omitempty"`
}

// ReportAck is the answer to a namespace report.
type ReportAck struct {
	Accepted int   `json:"accepted"`
	Rejected int   `json:"rejected"`
	Revision int64 `json:"revision"`
}

// Observation is one real Kubernetes object, reported as evidence.
//
// Each observation carries a trusted identity and a
// scan id per successful listing. A missing object keeps the name and UID it had
// when it was last seen: the server must be able to tell "this exact instance
// disappeared" from "I never saw one".
type Observation struct {
	GPUInterval   *GPUInterval `json:"gpu_interval,omitempty"`
	WorkspaceID   string       `json:"workspace_id"`
	CoderUserID   string       `json:"coder_user_id"`
	Namespace     string       `json:"namespace"`
	BuildID       string       `json:"build_id"`
	ReservationID string       `json:"reservation_id"`
	SpecRevision  int64        `json:"spec_revision"`
	Kind          string       `json:"kind"`
	Name          string       `json:"name"`
	UID           string       `json:"uid"`
	State         string       `json:"state"`
	CPU           int64        `json:"cpu_millicores,omitempty"`
	Memory        int64        `json:"memory_bytes,omitempty"`
	GPUStandard   int          `json:"gpu_standard,omitempty"`
	GPUPremium    int          `json:"gpu_premium,omitempty"`
	ObservedAt    time.Time    `json:"observed_at"`
	Source        string       `json:"source"`
	ScanID        string       `json:"scan_id"`
	ListComplete  bool         `json:"list_complete"`
}

// ObservationAck reports the discrepancies Policy detected.
type ObservationAck struct {
	Accepted int     `json:"accepted"`
	Drifts   []Drift `json:"drifts"`
	Rejected []struct {
		WorkspaceID string `json:"workspace_id"`
		Reason      string `json:"reason"`
	} `json:"rejected"`
}

// Drift is one ledger/object mismatch.
type Drift struct {
	WorkspaceID string `json:"workspace_id"`
	Kind        string `json:"kind"`
	Detail      string `json:"detail,omitempty"`
}

// ReportNamespaces sends a batch of namespace status rows and reads the acknowledgement.
func (c *Client) ReportNamespaces(ctx context.Context, statuses []NamespaceStatus) (ReportAck, error) {
	ack := ReportAck{}
	body, err := json.Marshal(map[string]any{
		"api_version": APIVersion,
		"kind":        "NamespaceStatusReport",
		"reported_at": time.Now().UTC(),
		"statuses":    statuses,
	})
	if err != nil {
		return ack, err
	}
	_, err = c.do(ctx, http.MethodPost, "/internal/v1/runtime/namespaces", body, &ack)
	return ack, err
}

// ReportObservations submits evidence for reconciling workspace reservations.
func (c *Client) ReportObservations(ctx context.Context, observations []Observation) (ObservationAck, error) {
	ack := ObservationAck{}
	body, err := json.Marshal(map[string]any{
		"api_version":  APIVersion,
		"kind":         "ObservationReport",
		"observations": observations,
	})
	if err != nil {
		return ack, err
	}
	_, err = c.do(ctx, http.MethodPost, "/internal/v1/runtime/observations", body, &ack)
	return ack, err
}
