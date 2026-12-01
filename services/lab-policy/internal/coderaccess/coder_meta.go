package coderaccess

import (
	"bufio"
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"strings"
	"time"

	"github.com/google/uuid"
)

// AgentMetadataOwn reads the first complete SSE data event from the official
// agent watch-metadata endpoint. It closes the response after one event and
// never buffers the long-lived stream.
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
	var agentID uuid.UUID
	for _, r := range ws.LatestBuild.Resources {
		for _, a := range r.Agents {
			if a.ID != uuid.Nil {
				agentID = a.ID
				break
			}
		}
		if agentID != uuid.Nil {
			break
		}
	}
	if agentID == uuid.Nil {
		return nil, fmt.Errorf("%w: the workspace has no current agent", ErrUpstream)
	}
	u := *c.apiBase
	u.Path = strings.TrimSuffix(u.Path, "/") + "/api/v2/workspaceagents/" + agentID.String() + "/watch-metadata"
	streamCtx, cancel := context.WithTimeout(ctx, 3*time.Second)
	defer cancel()
	req, err := http.NewRequestWithContext(streamCtx, http.MethodGet, u.String(), nil)
	if err != nil {
		return nil, fmt.Errorf("%w: request could not be built", ErrUpstream)
	}
	req.Header.Set("Accept", "text/event-stream")
	req.Header.Set("Coder-Session-Token", c.token)
	resp, err := c.http.Do(req)
	if err != nil {
		return nil, fmt.Errorf("%w: agent metadata is unavailable", ErrUpstream)
	}
	defer resp.Body.Close()
	if resp.StatusCode == http.StatusUnauthorized || resp.StatusCode == http.StatusForbidden {
		return nil, fmt.Errorf("%w: coder service credentials were rejected", ErrUpstream)
	}
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("%w: agent metadata returned status %d", ErrUpstream, resp.StatusCode)
	}
	scanner := bufio.NewScanner(resp.Body)
	scanner.Buffer(make([]byte, 4096), 1<<20)
	var data []string
	totalBytes := 0
	errorEvent := false
	for scanner.Scan() {
		if streamCtx.Err() != nil {
			return nil, fmt.Errorf("%w: agent metadata timed out", ErrUpstream)
		}
		line := strings.TrimRight(scanner.Text(), "\r")
		totalBytes += len(line) + 1
		if totalBytes > 1<<20 {
			return nil, fmt.Errorf("%w: agent metadata event exceeded the size limit", ErrUpstream)
		}
		if strings.HasPrefix(line, "event:") && strings.TrimSpace(strings.TrimPrefix(line, "event:")) == "error" {
			errorEvent = true
		}
		if line == "" {
			if len(data) == 0 {
				continue
			}
			if errorEvent {
				return nil, fmt.Errorf("%w: agent metadata stream reported an error event", ErrUpstream)
			}
			payload := strings.Join(data, "\n")
			raw, err := normalizeAgentMetadata(payload, ws.LatestBuild.ID.String(), agentID.String())
			if err != nil {
				return nil, err
			}
			return raw, nil
		}
		if strings.HasPrefix(line, "data:") {
			data = append(data, strings.TrimSpace(strings.TrimPrefix(line, "data:")))
		}
		// comments and other SSE fields are ignored
	}
	if err := scanner.Err(); err != nil {
		return nil, fmt.Errorf("%w: agent metadata stream failed", ErrUpstream)
	}
	return nil, fmt.Errorf("%w: agent metadata stream ended without data", ErrUpstream)
}

func normalizeAgentMetadata(payload, buildID, agentID string) (json.RawMessage, error) {
	var events []map[string]any
	if json.Unmarshal([]byte(payload), &events) != nil {
		return nil, fmt.Errorf("%w: agent metadata data event is not an array", ErrUpstream)
	}
	out := make([]map[string]any, 0, len(events))
	for _, e := range events {
		desc, _ := e["description"].(map[string]any)
		key, _ := desc["key"].(string)
		if key == "" {
			continue
		}
		result, _ := e["result"].(map[string]any)
		if result == nil {
			continue
		}
		if errText, _ := result["error"].(string); errText != "" {
			continue
		}
		out = append(out, map[string]any{"key": key, "result": result})
	}
	if len(out) == 0 {
		return nil, fmt.Errorf("%w: agent metadata has no usable entries", ErrUpstream)
	}
	return json.Marshal(map[string]any{"build_id": buildID, "agent_id": agentID, "agents": []any{map[string]any{"metadata": out}}})
}
