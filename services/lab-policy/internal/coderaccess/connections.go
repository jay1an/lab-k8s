package coderaccess

import (
	"encoding/base64"
	"fmt"
	"strconv"
	"strings"
)

// workspaceStatus maps the fixed v2.38.7 build status onto the frozen enum.
func workspaceStatus(build string) string {
	switch build {
	case "running":
		return "running"
	case "pending", "starting":
		return "starting"
	case "stopping", "canceling":
		return "stopping"
	case "stopped":
		return "stopped"
	case "failed":
		return "failed"
	case "deleting":
		return "deleting"
	case "deleted":
		return "deleted"
	default:
		return "unknown"
	}
}

// agents flattens agents from every resource of the latest build.
func (b coderBuild) agents() []coderAgent {
	out := make([]coderAgent, 0, 1)
	for _, resource := range b.Resources {
		out = append(out, resource.Agents...)
	}
	return out
}

// agentStatus summarises agent connectivity without claiming more than it knows.
// With several agents, one connected agent does not make the workspace healthy.
func agentStatus(build coderBuild) string {
	agents := build.agents()
	if len(agents) == 0 {
		if build.Status == "stopped" || build.Status == "stopping" || build.Status == "deleting" {
			return "disconnected"
		}
		return "unknown"
	}
	connected := 0
	connecting := 0
	for _, agent := range agents {
		switch agent.Status {
		case "connected":
			connected++
		case "connecting":
			connecting++
		}
	}
	switch {
	case connected == len(agents):
		return "connected"
	case connecting > 0:
		return "connecting"
	default:
		return "disconnected"
	}
}

// connection derives one frozen connection entry.
func (c *Client) connection(kind string, w coderWorkspace, agents []coderAgent, status string) Connection {
	none := Connection{Kind: kind, Status: "unavailable", AccessMode: "none"}

	switch status {
	case "running":
	case "starting":
		return withReason(Connection{Kind: kind, Status: "starting"}, "workspace_starting")
	case "stopping":
		return withReason(Connection{Kind: kind, Status: "stopped"}, "workspace_stopping")
	case "stopped", "deleted":
		return withReason(Connection{Kind: kind, Status: "stopped"}, "workspace_stopped")
	case "deleting":
		return withReason(Connection{Kind: kind, Status: "stopped"}, "workspace_stopped")
	case "failed":
		return withReason(Connection{Kind: kind, Status: "unavailable"}, "workspace_unavailable")
	default:
		return withReason(Connection{Kind: kind, Status: "unavailable"}, "capability_unknown")
	}

	if len(agents) == 0 {
		return withReason(Connection{Kind: kind, Status: "unavailable"}, "agent_disconnected")
	}
	if len(agents) > 1 {
		// More than one agent: the official page is the only place where the
		// user can pick one. SSH still targets the workspace as a whole.
		if kind == "ssh" {
			return c.sshConnection(w, agents)
		}
		return handoff(c.workspaceURL(w.OwnerName, w.Name), kind, "agent_selection_required")
	}
	agent := agents[0]
	if agent.Status == "connecting" {
		return withReason(Connection{Kind: kind, Status: "starting"}, "agent_connecting")
	}
	if agent.Status != "connected" {
		return withReason(Connection{Kind: kind, Status: "unavailable"}, "agent_disconnected")
	}
	if !agentPattern.MatchString(agent.Name) {
		// The agent name is part of every URL we would build; refuse it once.
		return withReason(Connection{Kind: kind, Status: "unavailable"}, "safe_target_unavailable")
	}

	switch kind {
	case "terminal":
		return Connection{
			Kind: kind, Status: "ready", AccessMode: "direct",
			Href: stringPtr(c.terminalURL(w.OwnerName, w.Name, agent.Name)),
		}
	case "jupyterlab":
		return c.appConnection(kind, w, agent, "jupyterlab")
	case "vscode_web":
		return c.appConnection(kind, w, agent, "code-server")
	case "vscode_desktop":
		// The fixed version hands the desktop client a short-lived session
		// token through an internal flow. There is no verified public endpoint
		// we may call from the backend, so this stays an official handoff.
		return handoff(c.workspaceURL(w.OwnerName, w.Name), kind, "official_handoff_required")
	case "ssh":
		return c.sshConnection(w, agents)
	case "ports":
		return handoff(c.workspaceURL(w.OwnerName, w.Name), kind, "official_handoff_required")
	default:
		return none
	}
}

// appConnection validates one template app before offering a link.
//
// The fixed UI's isWorkspaceAppEmbeddable requires !hidden && !external &&
// !command, and its health gate accepts "healthy" or "disabled": in v2.38.7
// "disabled" means the template configured no health check, which is the normal
// state for many apps and must not be reported as "not installed".
func (c *Client) appConnection(kind string, w coderWorkspace, agent coderAgent, slug string) Connection {
	var app *coderApp
	for i := range agent.Apps {
		if agent.Apps[i].Slug == slug {
			app = &agent.Apps[i]
			break
		}
	}
	if app == nil || app.Hidden {
		return withReason(Connection{Kind: kind, Status: "not_configured"}, "app_not_configured")
	}
	// External apps, command apps and non-owner shares are not proxied.
	if app.External || app.Command != "" || (app.SharingLevel != "" && app.SharingLevel != "owner") {
		return withReason(Connection{Kind: kind, Status: "unavailable"}, "safe_target_unavailable")
	}
	switch app.Health {
	case "healthy", "disabled":
		// "disabled" = no health check configured; the app is installed.
	case "initializing":
		return withReason(Connection{Kind: kind, Status: "starting"}, "app_starting")
	case "unhealthy":
		return withReason(Connection{Kind: kind, Status: "unavailable"}, "app_unhealthy")
	case "":
		// Missing health is unknown, not healthy: fail closed.
		return withReason(Connection{Kind: kind, Status: "unavailable"}, "capability_unknown")
	default:
		return withReason(Connection{Kind: kind, Status: "unavailable"}, "capability_unknown")
	}
	href, ok := c.appURL(w.OwnerName, w.Name, agent.Name, *app)
	if !ok {
		return withReason(Connection{Kind: kind, Status: "unavailable"}, "safe_target_unavailable")
	}
	return Connection{Kind: kind, Status: "ready", AccessMode: "direct", Href: stringPtr(href)}
}

// sshConnection returns the official CLI instruction. The command carries no
// token and the workspace name is validated upstream, so it cannot break out of
// the argument.
func (c *Client) sshConnection(w coderWorkspace, agents []coderAgent) Connection {
	connected := false
	for _, agent := range agents {
		if agent.Status == "connected" {
			connected = true
		}
	}
	if len(agents) == 0 || !connected {
		return withReason(Connection{Kind: "ssh", Status: "unavailable"}, "agent_disconnected")
	}
	if !workspacePattern.MatchString(w.Name) {
		return withReason(Connection{Kind: "ssh", Status: "unavailable"}, "safe_target_unavailable")
	}
	return Connection{
		Kind: "ssh", Status: "ready", AccessMode: "instruction",
		Command: stringPtr("coder ssh " + w.Name),
	}
}

func withReason(conn Connection, code string) Connection {
	conn.AccessMode = "none"
	conn.ReasonCode = &code
	return conn
}

func handoff(href, kind, code string) Connection {
	return Connection{
		Kind: kind, Status: "handoff", AccessMode: "coder_handoff",
		Href: stringPtr(href), ReasonCode: stringPtr(code),
	}
}

func stringPtr(v string) *string { return &v }

// --- opaque cursor -------------------------------------------------------

const cursorPrefix = "w1:"

// encodeCursor keeps the cursor opaque and bounded.
func encodeCursor(offset int) string {
	if offset < 0 {
		offset = 0
	}
	return base64.RawURLEncoding.EncodeToString([]byte(cursorPrefix + strconv.Itoa(offset)))
}

// decodeCursor refuses anything that is not a cursor this service produced.
func decodeCursor(cursor string) (int, error) {
	if cursor == "" {
		return 0, nil
	}
	if len(cursor) > 64 {
		return 0, fmt.Errorf("%w: cursor is too long", ErrInvalidRequest)
	}
	raw, err := base64.RawURLEncoding.DecodeString(cursor)
	if err != nil {
		return 0, fmt.Errorf("%w: cursor is malformed", ErrInvalidRequest)
	}
	text := string(raw)
	if !strings.HasPrefix(text, cursorPrefix) {
		return 0, fmt.Errorf("%w: cursor is not recognised", ErrInvalidRequest)
	}
	offset, err := strconv.Atoi(strings.TrimPrefix(text, cursorPrefix))
	if err != nil || offset < 0 || offset > 1_000_000 {
		return 0, fmt.Errorf("%w: cursor is out of range", ErrInvalidRequest)
	}
	return offset, nil
}
