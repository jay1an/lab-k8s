package coderaccess

import (
	"context"
	"encoding/json"
	"fmt"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

// WorkspaceBuildHistoryOwn returns the official Coder build history for one
// owned workspace. The history is what links a stop build to the exact start
// build it stopped; template-version equality alone is not enough.
func (c *Client) WorkspaceBuildHistoryOwn(ctx context.Context, ownerID, workspaceID uuid.UUID) ([]coder.Build, error) {
	if _, err := c.WorkspaceBuildOwn(ctx, ownerID, workspaceID); err != nil {
		return nil, err
	}
	var raw json.RawMessage
	if err := c.get(ctx, "/api/v2/workspaces/"+workspaceID.String()+"/builds", &raw); err != nil {
		return nil, err
	}
	var builds []coder.Build
	if err := json.Unmarshal(raw, &builds); err == nil {
		return builds, nil
	}
	var wrapped struct {
		Builds []coder.Build `json:"builds"`
	}
	if err := json.Unmarshal(raw, &wrapped); err != nil {
		return nil, fmt.Errorf("%w: invalid build history", ErrUpstream)
	}
	return wrapped.Builds, nil
}
