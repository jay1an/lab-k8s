package policy

import (
	"context"
	"encoding/json"
	"net/http"
	"net/url"
	"strconv"
	"time"
)

// ActivePodsRequest identifies one exact reservation generation. Every field
// is required by the internal active-pods read contract.
type ActivePodsRequest struct {
	WorkspaceID   string
	OwnerID       string
	Namespace     string
	BuildID       string
	ReservationID string
	SpecRevision  int64
}

type ActivePod struct {
	Name         string    `json:"name"`
	UID          string    `json:"uid"`
	State        string    `json:"state"`
	ObservedAt   time.Time `json:"observed_at"`
	ScanID       string    `json:"scan_id"`
	ListComplete bool      `json:"list_complete"`
}

type ActivePods struct {
	WorkspaceID      string      `json:"workspace_id"`
	BuildID          string      `json:"build_id"`
	ReservationID    string      `json:"reservation_id"`
	SpecRevision     int64       `json:"spec_revision"`
	Namespace        string      `json:"namespace"`
	ReservationState string      `json:"reservation_state"`
	Pods             []ActivePod `json:"pods"`
	// A succeeded Pod remains tracked until absence is confirmed. It
	// must not appear in the live Pods or PodUIDs response.
	SucceededPods []ActivePod `json:"succeeded_pods,omitempty"`
	PodUIDs       []string    `json:"pod_uids"`
}

// ReleasedRequest names one exact instance, never "the latest live one".
type ReleasedRequest struct {
	WorkspaceID   string    `json:"workspace_id"`
	CoderUserID   string    `json:"coder_user_id"`
	Namespace     string    `json:"namespace"`
	BuildID       string    `json:"build_id"`
	ReservationID string    `json:"reservation_id"`
	SpecRevision  int64     `json:"spec_revision"`
	ObjectUID     string    `json:"object_uid"`
	Reason        string    `json:"reason"`
	ObservedAt    time.Time `json:"observed_at"`
	ScanID        string    `json:"scan_id"`
}

// NeverCreatedReleaseRequest is the R15 contract for a reservation that never
// produced any trusted Pod observation. All three lists must be complete and
// empty; the Policy server independently verifies the official build state.
type NeverCreatedReleaseRequest struct {
	WorkspaceID         string    `json:"workspace_id"`
	CoderUserID         string    `json:"coder_user_id"`
	Namespace           string    `json:"namespace"`
	BuildID             string    `json:"build_id"`
	ReservationID       string    `json:"reservation_id"`
	SpecRevision        int64     `json:"spec_revision"`
	ScanID              string    `json:"scan_id"`
	ListComplete        bool      `json:"list_complete"`
	Pods                []string  `json:"pods"`
	Controllers         []string  `json:"controllers"`
	Jobs                []string  `json:"jobs"`
	ObservedAt          time.Time `json:"observed_at"`
	Reason              string    `json:"reason,omitempty"`
	WorkspaceTerminated bool      `json:"workspace_terminated,omitempty"`
}

// ReleaseNeverCreated calls the R15 endpoint. Non-2xx responses come back as
// *Error so the controller can keep its evidence and retry.
func (c *Client) ReleaseNeverCreated(ctx context.Context, workspaceID string, req NeverCreatedReleaseRequest) (bool, error) {
	body, err := json.Marshal(req)
	if err != nil {
		return false, err
	}
	out := struct {
		Released bool `json:"released"`
	}{}
	_, err = c.do(ctx, http.MethodPost,
		"/internal/v1/workspaces/"+url.PathEscape(workspaceID)+"/released-never-created", body, &out)
	if err != nil {
		return false, err
	}
	return out.Released, nil
}

// ActivePods reads the server's authoritative active Pod identities for one
// exact reservation generation. A 404/error is not evidence that a cached Pod
// disappeared; callers must retain capacity and retry.
func (c *Client) ActivePods(ctx context.Context, req ActivePodsRequest) (ActivePods, error) {
	q := url.Values{}
	q.Set("owner_id", req.OwnerID)
	q.Set("namespace", req.Namespace)
	q.Set("build_id", req.BuildID)
	q.Set("reservation_id", req.ReservationID)
	q.Set("spec_revision", strconv.FormatInt(req.SpecRevision, 10))
	path := "/internal/v1/workspaces/" + url.PathEscape(req.WorkspaceID) + "/active-pods?" + q.Encode()
	out := ActivePods{}
	if _, err := c.do(ctx, http.MethodGet, path, nil, &out); err != nil {
		return ActivePods{}, err
	}
	return out, nil
}

// ReleaseWorkspace reports that one exact workspace instance disappeared.
func (c *Client) ReleaseWorkspace(ctx context.Context, req ReleasedRequest) (bool, error) {
	if req.Reason == "" {
		req.Reason = "reclaimed"
	}
	body, err := json.Marshal(req)
	if err != nil {
		return false, err
	}
	out := struct {
		Released bool `json:"released"`
	}{}
	_, err = c.do(ctx, http.MethodPost,
		"/internal/v1/workspaces/"+url.PathEscape(req.WorkspaceID)+"/released", body, &out)
	return out.Released, err
}
