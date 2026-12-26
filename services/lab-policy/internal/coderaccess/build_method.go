package coderaccess

import (
	"context"
	"fmt"

	"github.com/google/uuid"
)

type WorkspaceBuild struct {
	WorkspaceID       uuid.UUID
	OwnerID           uuid.UUID
	BuildID           uuid.UUID
	TemplateVersionID uuid.UUID
	Transition        string
	Status            string
	Outdated          *bool
}

func (w coderWorkspace) currentBuild() (WorkspaceBuild, error) {
	b := w.LatestBuild
	if b.WorkspaceID != uuid.Nil && b.WorkspaceID != w.ID || b.WorkspaceOwnerID != uuid.Nil && b.WorkspaceOwnerID != w.OwnerID {
		return WorkspaceBuild{}, fmt.Errorf("%w: build identity does not match workspace", ErrUpstream)
	}
	return WorkspaceBuild{
		WorkspaceID: b.WorkspaceID, OwnerID: b.WorkspaceOwnerID,
		BuildID: b.ID, TemplateVersionID: b.TemplateVersionID,
		Transition: b.Transition, Status: b.Status, Outdated: w.Outdated,
	}, nil
}

func (b WorkspaceBuild) complete() bool {
	return b.WorkspaceID != uuid.Nil && b.OwnerID != uuid.Nil && b.BuildID != uuid.Nil && b.TemplateVersionID != uuid.Nil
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
	build, err := ws.currentBuild()
	if err != nil {
		return nil, err
	}
	return &build, nil
}

func (c *Client) WorkspaceBuildInfoOwn(ctx context.Context, ownerID, workspaceID uuid.UUID) (uuid.UUID, uuid.UUID, *bool, error) {
	b, err := c.WorkspaceBuildOwn(ctx, ownerID, workspaceID)
	if err != nil {
		return uuid.Nil, uuid.Nil, nil, err
	}
	return b.BuildID, b.TemplateVersionID, b.Outdated, nil
}

func (c *Client) WorkspaceBuildStateOwn(ctx context.Context, ownerID, workspaceID uuid.UUID) (uuid.UUID, uuid.UUID, string, string, error) {
	b, err := c.WorkspaceBuildOwn(ctx, ownerID, workspaceID)
	if err != nil {
		return uuid.Nil, uuid.Nil, "", "", err
	}
	return b.BuildID, b.TemplateVersionID, b.Transition, b.Status, nil
}
