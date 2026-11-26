package coderaccess

import (
	"context"
	"fmt"

	"github.com/google/uuid"
)

type WorkspaceBuild struct {
	BuildID           uuid.UUID
	TemplateVersionID uuid.UUID
	Outdated          *bool
}

func (c *Client) WorkspaceBuildOwn(ctx context.Context, ownerID, workspaceID uuid.UUID) (*WorkspaceBuild, error) {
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
	return &WorkspaceBuild{BuildID: ws.LatestBuild.ID, TemplateVersionID: ws.LatestBuild.TemplateVersionID, Outdated: ws.Outdated}, nil
}

func (c *Client) WorkspaceBuildInfoOwn(ctx context.Context, ownerID, workspaceID uuid.UUID) (uuid.UUID, uuid.UUID, *bool, error) {
	b, err := c.WorkspaceBuildOwn(ctx, ownerID, workspaceID)
	if err != nil {
		return uuid.Nil, uuid.Nil, nil, err
	}
	return b.BuildID, b.TemplateVersionID, b.Outdated, nil
}
