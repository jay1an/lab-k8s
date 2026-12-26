package coderaccess

import (
	"context"
	"encoding/json"
	"fmt"
	"net/url"
	"time"

	"github.com/google/uuid"
)

// ListOwn returns the frozen WorkspaceList for one verified owner.
func (c *Client) ListOwn(ctx context.Context, ownerID uuid.UUID, limit int, cursor string) (json.RawMessage, error) {
	raw, _, err := c.ListOwnWithBuilds(ctx, ownerID, limit, cursor)
	return raw, err
}

// ListOwnWithBuilds keeps the build evidence and visible page in the same
// Coder observation. Build IDs remain internal and never enter the public
// list JSON. Legacy partial responses carry no proof for the affected rows.
func (c *Client) ListOwnWithBuilds(ctx context.Context, ownerID uuid.UUID, limit int, cursor string) (json.RawMessage, map[uuid.UUID]WorkspaceBuild, error) {
	if ownerID == uuid.Nil {
		return nil, nil, fmt.Errorf("%w: owner id is required", ErrInvalidRequest)
	}
	if limit < 1 || limit > 100 {
		return nil, nil, fmt.Errorf("%w: limit must be between 1 and 100", ErrInvalidRequest)
	}
	offset, err := decodeCursor(cursor)
	if err != nil {
		return nil, nil, err
	}
	user, err := c.user(ctx, ownerID)
	if err != nil {
		return nil, nil, err
	}

	query := url.Values{}
	query.Set("q", fmt.Sprintf("owner:%q", user.Username))
	query.Set("limit", fmt.Sprint(limit))
	query.Set("offset", fmt.Sprint(offset))

	page := coderWorkspacesResponse{}
	if err := c.get(ctx, "/api/v2/workspaces?"+query.Encode(), &page); err != nil {
		return nil, nil, err
	}
	if page.Workspaces == nil || page.Count == nil {
		return nil, nil, fmt.Errorf("%w: the workspace list response is missing required fields", ErrUpstream)
	}
	if *page.Count < 0 || *page.Count < len(*page.Workspaces) || len(*page.Workspaces) > limit {
		return nil, nil, fmt.Errorf("%w: the workspace list count is inconsistent", ErrUpstream)
	}

	now := c.now().UTC().Format(time.RFC3339)
	list := WorkspaceList{Items: make([]WorkspaceSummary, 0, len(*page.Workspaces))}
	builds := make(map[uuid.UUID]WorkspaceBuild, len(*page.Workspaces))
	seen := make(map[uuid.UUID]bool, len(*page.Workspaces))
	for _, w := range *page.Workspaces {
		if err := validateWorkspaceShape(w); err != nil {
			return nil, nil, err
		}
		if w.OwnerID != ownerID {
			// Another account leaked into the page: never forward it.
			continue
		}
		if !ownerPattern.MatchString(w.OwnerName) || !workspacePattern.MatchString(w.Name) {
			continue
		}
		if w.ID == uuid.Nil || seen[w.ID] {
			return nil, nil, fmt.Errorf("%w: missing or repeated workspace identity", ErrUpstream)
		}
		seen[w.ID] = true
		build, err := w.currentBuild()
		if err != nil {
			return nil, nil, err
		}
		if build.complete() {
			builds[w.ID] = build
		}
		list.Items = append(list.Items, WorkspaceSummary{
			ID:          w.ID.String(),
			OwnerID:     w.OwnerID.String(),
			OwnerName:   w.OwnerName,
			Name:        w.Name,
			Status:      workspaceStatus(w.LatestBuild.Status),
			AgentStatus: agentStatus(w.LatestBuild),
			CoderURL:    c.workspaceURL(w.OwnerName, w.Name),
			ObservedAt:  now,
		})
	}
	if next := offset + len(*page.Workspaces); next < *page.Count && len(*page.Workspaces) > 0 {
		cursorValue := encodeCursor(next)
		list.NextCursor = &cursorValue
	}
	raw, err := json.Marshal(list)
	if err != nil {
		return nil, nil, err
	}
	return raw, builds, nil
}
