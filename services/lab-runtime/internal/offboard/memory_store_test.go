package offboard

import (
	"context"
	"sync"
)

// MemoryStore is the restart/replay test store.
type MemoryStore struct {
	mu    sync.Mutex
	state State
}

func cloneState(state State) State {
	result := state
	result.Workspaces = make(map[string]WorkspaceState, len(state.Workspaces))
	for key, ws := range state.Workspaces {
		ws.PodUIDs = append([]string(nil), ws.PodUIDs...)
		result.Workspaces[key] = ws
	}
	result.DAVLeftovers = append([]string(nil), state.DAVLeftovers...)
	result.BootstrapLeftovers = append([]string(nil), state.BootstrapLeftovers...)
	result.UnknownLeftovers = append([]string(nil), state.UnknownLeftovers...)
	return result
}
func (m *MemoryStore) Load(context.Context) (State, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	return cloneState(m.state), nil
}
func (m *MemoryStore) Save(_ context.Context, state State) error {
	m.mu.Lock()
	defer m.mu.Unlock()
	m.state = cloneState(state)
	return nil
}
