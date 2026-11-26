package coderaccess

import (
	"context"
	"encoding/json"
	"fmt"

	"github.com/google/uuid"
)

// AgentMetadataOwn reads one workspace's official agent metadata. The same
// read-only service token/scopes used by ListOwn are reused; ownership is
// rechecked against the returned workspace object.
func (c *Client) AgentMetadataOwn(ctx context.Context, ownerID, workspaceID uuid.UUID) (json.RawMessage, error) {
	if ownerID == uuid.Nil || workspaceID == uuid.Nil {
		return nil, fmt.Errorf("%w: owner and workspace ids are required", ErrInvalidRequest)
	}
	var ws coderWorkspace
	if err := c.get(ctx, "/api/v2/workspaces/"+workspaceID.String(), &ws); err != nil {
		return nil, err
	}
	if ws.ID != workspaceID || ws.OwnerID != ownerID {
		return nil, fmt.Errorf("%w: the workspace belongs to another owner", ErrUpstream)
	}
	var raw json.RawMessage
	if err := c.get(ctx, "/api/v2/workspaces/"+workspaceID.String()+"/agent-metadata", &raw); err != nil {
		return nil, err
	}
	if len(raw) == 0 {
		return nil, fmt.Errorf("%w: empty agent metadata", ErrUpstream)
	}
	return raw, nil
}
