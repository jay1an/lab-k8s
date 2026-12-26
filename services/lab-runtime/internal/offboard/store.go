package offboard

import (
	"context"
	"encoding/json"
	"fmt"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/project"
)

// ConfigMapStore persists the executor state in the runtime namespace. The
// existing runtime Role already has configmaps get/create/update/patch.
type ConfigMapStore struct {
	Client    *kube.Client
	Namespace string
	Name      string
}

var configMapResource = kube.Resource{Version: "v1", Plural: "configmaps"}

func (s ConfigMapStore) Load(ctx context.Context) (State, error) {
	obj, found, err := s.Client.GetObject(ctx, configMapResource, s.Namespace, s.Name)
	if err != nil {
		return State{}, err
	}
	if !found {
		return State{Workspaces: map[string]WorkspaceState{}}, nil
	}
	raw := ""
	if data, ok := obj["data"].(map[string]any); ok {
		raw, _ = data["state.json"].(string)
	}
	if raw == "" {
		return State{Workspaces: map[string]WorkspaceState{}}, nil
	}
	var state State
	if err := json.Unmarshal([]byte(raw), &state); err != nil {
		return State{}, fmt.Errorf("decode offboard state: %w", err)
	}
	if state.Workspaces == nil {
		state.Workspaces = map[string]WorkspaceState{}
	}
	return state, nil
}

func (s ConfigMapStore) Save(ctx context.Context, state State) error {
	if state.Workspaces == nil {
		state.Workspaces = map[string]WorkspaceState{}
	}
	raw, err := json.Marshal(state)
	if err != nil {
		return err
	}
	obj := map[string]any{"apiVersion": "v1", "kind": "ConfigMap",
		"metadata": map[string]any{"name": s.Name, "namespace": s.Namespace,
			"labels": map[string]any{"app.kubernetes.io/name": "lab-runtime"}},
		"data": map[string]any{"state.json": string(raw)}}
	_, err = s.Client.ApplyObject(ctx, project.FieldManager, configMapResource, s.Namespace, s.Name, obj)
	return err
}
