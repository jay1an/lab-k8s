package controller

import (
	"context"
	"encoding/json"
	"fmt"
	"maps"
	"sync"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/project"
)

// StateStore persists the last applied revision and the UIDs already observed,
// so a restarted controller does not release a workspace it simply forgot.
type StateStore interface {
	Load(ctx context.Context) (State, error)
	Save(ctx context.Context, state State) error
}

// State is the durable controller memory.
type State struct {
	Revision int64               `json:"revision"`
	Observed map[string]Observed `json:"observed"`
}

// ObservedObject is the last evidence for a specific Pod. The identity is
// kept so a later "missing" observation can name the exact object that went
// away instead of sending an empty one.
type ObservedObject struct {
	UID           string `json:"uid,omitempty"`
	Name          string `json:"name,omitempty"`
	BuildID       string `json:"build_id,omitempty"`
	ReservationID string `json:"reservation_id,omitempty"`
	SpecRevision  int64  `json:"spec_revision,omitempty"`
}

// Observed tracks the primary Pod and any earlier Pods in this generation.
type Observed struct {
	UID           string `json:"uid,omitempty"`
	Name          string `json:"name,omitempty"`
	BuildID       string `json:"build_id,omitempty"`
	ReservationID string `json:"reservation_id,omitempty"`
	SpecRevision  int64  `json:"spec_revision,omitempty"`
	Misses        int    `json:"misses,omitempty"`
	// NeverCreated counts consecutive complete scans in which no pod, controller
	// or job existed for this workspace instance.
	NeverCreated         int  `json:"never_created,omitempty"`
	NeverCreatedReleased bool `json:"never_created_released,omitempty"`
	// Objects retains every pod UID seen for this workspace generation. A
	// rollout can briefly have more than one Pod for one reservation; each
	// disappeared UID must be reported missing or the old active observation
	// keeps the reservation held forever.
	Objects map[string]ObservedObject `json:"objects,omitempty"`
}

// clone separates in-flight changes from the last durable checkpoint,
// including UIDs collected during a multi-Pod rollout. Observation times
// belong to the Policy heartbeat and are deliberately not persisted here.
func (s State) clone() State {
	snapshot := State{Revision: s.Revision, Observed: make(map[string]Observed, len(s.Observed))}
	for wsID, seen := range s.Observed {
		seen.Objects = maps.Clone(seen.Objects)
		snapshot.Observed[wsID] = seen
	}
	return snapshot
}

// ConfigMapStore keeps the state in a ConfigMap in the controller's namespace.
type ConfigMapStore struct {
	Client    *kube.Client
	Namespace string
	Name      string
}

var ConfigMapResource = kube.Core("configmaps")

func (s ConfigMapStore) Load(ctx context.Context) (State, error) {
	obj, found, err := s.Client.GetObject(ctx, ConfigMapResource, s.Namespace, s.Name)
	if err != nil {
		return State{}, err
	}
	if !found {
		return State{Observed: map[string]Observed{}}, nil
	}
	raw := ""
	if data, ok := obj["data"].(map[string]any); ok {
		raw, _ = data["state.json"].(string)
	}
	if raw == "" {
		return State{Observed: map[string]Observed{}}, nil
	}
	state := State{}
	if err := json.Unmarshal([]byte(raw), &state); err != nil {
		return State{}, fmt.Errorf("decode controller state: %w", err)
	}
	if state.Observed == nil {
		state.Observed = map[string]Observed{}
	}
	return state, nil
}

func (s ConfigMapStore) Save(ctx context.Context, state State) error {
	if state.Observed == nil {
		state.Observed = map[string]Observed{}
	}
	raw, err := json.Marshal(state)
	if err != nil {
		return err
	}
	obj := map[string]any{
		"apiVersion": "v1",
		"kind":       "ConfigMap",
		"metadata": map[string]any{
			"name":      s.Name,
			"namespace": s.Namespace,
			"labels":    map[string]any{"app.kubernetes.io/name": "lab-runtime"},
		},
		"data": map[string]any{"state.json": string(raw)},
	}
	_, err = s.Client.ApplyObject(ctx, project.FieldManager, ConfigMapResource, s.Namespace, s.Name, obj)
	return err
}

// MemoryStore is used by tests and single-shot runs.
type MemoryStore struct {
	mu    sync.Mutex
	state State
}

func (m *MemoryStore) Load(context.Context) (State, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	return m.state.clone(), nil
}

func (m *MemoryStore) Save(_ context.Context, state State) error {
	m.mu.Lock()
	defer m.mu.Unlock()
	m.state = state.clone()
	return nil
}

func (c *Controller) loadState(ctx context.Context) (State, error) {
	if c.Store == nil {
		return State{Observed: map[string]Observed{}}, nil
	}
	state, err := c.Store.Load(ctx)
	if state.Observed == nil {
		state.Observed = map[string]Observed{}
	}
	return state, err
}
