package httpapi

import (
	"encoding/json"
	"fmt"
	"net/http"
	"net/url"
	"strings"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
)

type connection struct {
	Kind       string  `json:"kind"`
	Status     string  `json:"status"`
	AccessMode string  `json:"access_mode"`
	Href       *string `json:"href"`
	Command    *string `json:"command"`
	ReasonCode *string `json:"reason_code"`
}

type workspaceConnections struct {
	WorkspaceID     uuid.UUID    `json:"workspace_id"`
	WorkspaceStatus string       `json:"workspace_status"`
	CoderURL        string       `json:"coder_url"`
	ObservedAt      string       `json:"observed_at"`
	Items           []connection `json:"items"`
}

var (
	connKinds   = []string{"terminal", "jupyterlab", "vscode_web", "vscode_desktop", "ssh", "ports"}
	connStatus  = map[string]bool{"ready": true, "starting": true, "stopped": true, "not_configured": true, "unavailable": true, "handoff": true}
	accessModes = map[string]bool{"direct": true, "coder_handoff": true, "instruction": true, "none": true}
	connReasons = map[string]bool{"workspace_stopped": true, "workspace_starting": true, "workspace_stopping": true, "workspace_unavailable": true, "agent_connecting": true, "agent_disconnected": true, "agent_selection_required": true, "app_not_configured": true, "app_starting": true, "app_unhealthy": true, "capability_unknown": true, "official_handoff_required": true, "safe_target_unavailable": true, "cli_setup_required": true}
)

// handleWorkspaceConnections returns connection capabilities for one workspace
// owned by the verified caller.
func (s *Server) handleWorkspaceConnections(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	noStore(w)
	wsID, err := uuid.Parse(r.PathValue("workspace_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid workspace id"))
		return
	}
	if s.Workspaces == nil {
		writeErr(w, r, model.NewError(model.CodeUnavailable,
			"the Coder access service is not configured").WithDetail("reason", "coder_access_not_configured"))
		return
	}
	raw, err := s.Workspaces.ConnectionsOwn(r.Context(), id.SubjectID, wsID)
	if err != nil {
		s.Logger.Warn("connections failed", "err", err)
		writeErr(w, r, mapReaderError(err))
		return
	}
	if err := checkConnectionsPresence(raw); err != nil {
		writeErr(w, r, mapReaderError(err))
		return
	}
	var conns workspaceConnections
	if err := decodeStrict(raw, &conns); err != nil {
		writeErr(w, r, mapReaderError(err))
		return
	}
	if err := s.validateConnections(&conns, id.SubjectID, wsID); err != nil {
		writeErr(w, r, mapReaderError(err))
		return
	}
	writeJSON(w, http.StatusOK, conns)
}

func checkConnectionsPresence(raw json.RawMessage) error {
	m, err := objectKeys(raw, "connections")
	if err != nil {
		return err
	}
	if err := requireKeys(m, "connections", "workspace_id", "workspace_status", "coder_url", "observed_at", "items"); err != nil {
		return err
	}
	items, err := requireArray(m, "connections", "items")
	if err != nil {
		return err
	}
	for i, it := range items {
		o, err := objectKeys(it, fmt.Sprintf("connection[%d]", i))
		if err != nil {
			return err
		}
		if err := requireKeys(o, "connection", "kind", "status", "access_mode", "href", "command", "reason_code"); err != nil {
			return err
		}
	}
	return nil
}

func (s *Server) validateConnections(v *workspaceConnections, owner, ws uuid.UUID) error {
	if v.WorkspaceID != ws || !wsStatuses[v.WorkspaceStatus] || !validRFC3339(v.ObservedAt) {
		return fmt.Errorf("%w: workspace identity", errBadUpstream)
	}
	if err := s.validateOfficialURL(v.CoderURL); err != nil {
		return err
	}
	if len(v.Items) != 6 {
		return fmt.Errorf("%w: connection count", errBadUpstream)
	}
	seen := map[string]bool{}
	for i := range v.Items {
		c := &v.Items[i]
		if !connStatus[c.Status] || !accessModes[c.AccessMode] || seen[c.Kind] {
			return fmt.Errorf("%w: connection %d", errBadUpstream, i)
		}
		seen[c.Kind] = true
		if c.ReasonCode != nil && !connReasons[*c.ReasonCode] {
			return fmt.Errorf("%w: reason code", errBadUpstream)
		}
		if err := validateConnectionShape(c); err != nil {
			return err
		}
		if c.Href != nil {
			if err := s.validateConnectionURL(*c.Href); err != nil {
				return err
			}
		}
	}
	for _, k := range connKinds {
		if !seen[k] {
			return fmt.Errorf("%w: missing connection %s", errBadUpstream, k)
		}
	}
	// A stopped workspace cannot claim any connection is ready.
	if v.WorkspaceStatus == "stopped" || v.WorkspaceStatus == "deleted" ||
		v.WorkspaceStatus == "deleting" || v.WorkspaceStatus == "failed" {
		for i := range v.Items {
			if v.Items[i].Status == "ready" || v.Items[i].Status == "handoff" {
				return fmt.Errorf("%w: ready connection on an inactive workspace", errBadUpstream)
			}
		}
	}
	return nil
}

// validateConnectionShape enforces the status/access/href/command matrix from
// the frozen contract, so contradictory data fails closed.
func validateConnectionShape(c *connection) error {
	bad := func() error { return fmt.Errorf("%w: contradictory connection %s", errBadUpstream, c.Kind) }
	switch c.Status {
	case "ready":
		switch c.AccessMode {
		case "direct":
			if c.Href == nil || c.Command != nil {
				return bad()
			}
		case "instruction":
			if c.Command == nil || c.Href != nil || *c.Command == "" {
				return bad()
			}
		default:
			return bad()
		}
	case "handoff":
		if c.AccessMode != "coder_handoff" || c.Href == nil || c.Command != nil {
			return bad()
		}
	case "stopped", "starting", "not_configured", "unavailable":
		if c.AccessMode != "none" || c.Href != nil || c.Command != nil {
			return bad()
		}
		if c.ReasonCode == nil {
			return bad()
		}
	}
	return nil
}

// --- URL trust ---

// mainOrigin returns the configured public site and its explicit port, if any.
func (s *Server) mainOrigin() (*url.URL, bool) {
	if s.CoderAccessURL == nil || s.CoderAccessURL.Host == "" {
		return nil, false
	}
	return s.CoderAccessURL, true
}

func portMatches(got, want string) bool {
	if want == "" || want == "443" {
		return got == "" || got == "443"
	}
	return got == want
}

func hostUnder(host, base string) bool {
	host = strings.ToLower(host)
	base = strings.ToLower(base)
	return host == base || strings.HasSuffix(host, "."+base)
}

// validateOfficialURL accepts only the configured main origin.
func (s *Server) validateOfficialURL(raw string) error {
	if raw == "" || len(raw) > 4096 {
		return fmt.Errorf("%w: url", errBadUpstream)
	}
	u, err := url.Parse(raw)
	if err != nil || u.Scheme != "https" || u.User != nil || u.Host == "" {
		return fmt.Errorf("%w: url scheme", errBadUpstream)
	}
	main, ok := s.mainOrigin()
	if !ok {
		return fmt.Errorf("%w: no configured access URL", errBadUpstream)
	}
	if !strings.EqualFold(u.Hostname(), main.Hostname()) {
		return fmt.Errorf("%w: foreign host", errBadUpstream)
	}
	if !portMatches(u.Port(), main.Port()) {
		return fmt.Errorf("%w: unexpected port", errBadUpstream)
	}
	return nil
}

// validateConnectionURL accepts the main origin or an application host under
// the configured app wildcard. The app hostname is a separate, explicit trust
// root; it is never derived from the response URL.
func (s *Server) validateConnectionURL(raw string) error {
	if err := s.validateOfficialURL(raw); err == nil {
		return nil
	}
	u, err := url.Parse(raw)
	if err != nil || u.Scheme != "https" || u.User != nil || u.Host == "" {
		return fmt.Errorf("%w: url scheme", errBadUpstream)
	}
	if s.CoderAppHostname == "" {
		return fmt.Errorf("%w: no configured app hostname", errBadUpstream)
	}
	base := strings.TrimPrefix(strings.ToLower(s.CoderAppHostname), "*.")
	if !strings.HasSuffix(strings.ToLower(u.Hostname()), "."+base) || u.Hostname() == base {
		return fmt.Errorf("%w: foreign app host", errBadUpstream)
	}
	if u.Port() != "" && u.Port() != "443" {
		return fmt.Errorf("%w: unexpected app port", errBadUpstream)
	}
	return nil
}

// validateCoderURL keeps the earlier helper name used by review probes; it
// now applies the same main-origin plus app-wildcard rule.
func (s *Server) validateCoderURL(raw string) error {
	return s.validateConnectionURL(raw)
}
