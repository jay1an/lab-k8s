package offboard

import (
	"sort"
	"time"
)

// Status is the visible result of one reconcile. Workspaces are sorted by
// workspace/build; leftover lists name DAV/bootstrap/unknown objects that were
// observed but deliberately not stopped.
type Status struct {
	OwnerID            string           `json:"owner_id"`
	StorageID          string           `json:"storage_id"`
	Generation         int64            `json:"generation,omitempty"`
	Phase              string           `json:"phase,omitempty"`
	State              string           `json:"state"`
	Account            AccountState     `json:"account,omitempty"`
	Workspaces         []WorkspaceState `json:"workspaces,omitempty"`
	DAVLeftovers       []string         `json:"dav_leftovers,omitempty"`
	BootstrapLeftovers []string         `json:"bootstrap_leftovers,omitempty"`
	UnknownLeftovers   []string         `json:"unknown_leftovers,omitempty"`
	LastError          string           `json:"last_error,omitempty"`
	ObservedAt         time.Time        `json:"observed_at"`
}

// Account suspension and workspace stops are independent. Surface a failed
// suspension even when there were no targets or all of them have stopped.
func (s State) summary() (string, string) {
	if s.Account.State == StateFailed || s.Account.LastError != "" {
		return "blocked", s.Account.LastError
	}
	if len(s.Workspaces) == 0 {
		return "observed", ""
	}
	kind := "complete"
	var blocked, progress string
	for _, ws := range s.sortedWorkspaces() {
		switch ws.State {
		case StateFailed, StateBlocked:
			kind = "blocked"
			if blocked == "" {
				blocked = ws.LastError
			}
		case StateStopped:
		default:
			if kind != "blocked" {
				kind = "running"
			}
			if progress == "" {
				progress = ws.LastError
			}
		}
	}
	if kind == "blocked" {
		return kind, blocked
	}
	return kind, progress
}

func (s State) sortedWorkspaces() []WorkspaceState {
	var out []WorkspaceState
	for _, ws := range s.Workspaces {
		out = append(out, ws)
	}
	sort.Slice(out, func(i, j int) bool {
		if out[i].WorkspaceID != out[j].WorkspaceID {
			return out[i].WorkspaceID < out[j].WorkspaceID
		}
		return out[i].BuildID < out[j].BuildID
	})
	return out
}

func (e *Executor) result(state State, kind, lastError string, now time.Time, err error) ([]Status, error) {
	st := Status{OwnerID: e.OwnerID, StorageID: e.StorageID, Generation: state.Generation,
		Phase: state.Phase, State: kind, Account: state.Account,
		DAVLeftovers:       append([]string(nil), state.DAVLeftovers...),
		BootstrapLeftovers: append([]string(nil), state.BootstrapLeftovers...),
		UnknownLeftovers:   append([]string(nil), state.UnknownLeftovers...),
		LastError:          lastError, ObservedAt: now}
	st.Workspaces = state.sortedWorkspaces()
	e.logStatus(st)
	return []Status{st}, err
}

func (e *Executor) logStatus(st Status) {
	if e.Logger == nil {
		return
	}
	e.Logger.Info("exchange offboard status", "owner", st.OwnerID, "storage", st.StorageID,
		"state", st.State, "error", st.LastError, "workspaces", len(st.Workspaces),
		"dav_leftovers", len(st.DAVLeftovers), "bootstrap_leftovers", len(st.BootstrapLeftovers),
		"unknown_leftovers", len(st.UnknownLeftovers))
	if st.Account.LastError != "" {
		e.Logger.Warn("exchange offboard account suspend failed", "owner", st.OwnerID, "error", st.Account.LastError)
	}
	for _, ws := range st.Workspaces {
		if ws.LastError != "" {
			e.Logger.Warn("exchange offboard workspace blocked", "owner", st.OwnerID,
				"workspace", ws.WorkspaceID, "build", ws.BuildID, "state", ws.State, "error", ws.LastError)
		}
	}
}
