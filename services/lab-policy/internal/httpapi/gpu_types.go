package httpapi

import (
	"context"
	"encoding/json"
	"net/http"
	"strings"
	"time"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
)

func (s *Server) maxSingleNodeByType(ctx context.Context, items []model.GPUType) map[string]*int {
	out := map[string]*int{}
	if s.Resources == nil {
		return out
	}
	raw, err := s.Resources.Snapshot(ctx)
	if err != nil {
		return out
	}
	var snap resourceSnapshot
	if json.Unmarshal(raw, &snap) != nil {
		return out
	}
	var presence struct {
		Nodes []struct {
			Name      string                     `json:"name"`
			Allocated map[string]json.RawMessage `json:"allocated"`
		} `json:"nodes"`
	}
	if json.Unmarshal(raw, &presence) != nil {
		return out
	}
	allocKnown := map[string]bool{}
	for _, n := range presence.Nodes {
		allocKnown[n.Name] = isNumber(n.Allocated["gpu_cards"])
	}
	now := s.now().UTC()
	if snap.Sources.Inventory.Status != "fresh" || snap.Sources.Allocations.Status != "fresh" ||
		snap.Sources.Inventory.FreshUntil == nil || snap.Sources.Allocations.FreshUntil == nil ||
		now.After(parseRFC3339(snap.Sources.Inventory.FreshUntil)) || now.After(parseRFC3339(snap.Sources.Allocations.FreshUntil)) {
		return out
	}
	for _, t := range items {
		var best *int
		unknown := false
		for _, n := range snap.Nodes {
			if n.Ready == nil || !*n.Ready || n.Cordoned || n.WorkspaceEligible == nil || !*n.WorkspaceEligible ||
				!n.GPUDevicesComplete || len(n.GPUDevices) == 0 {
				continue
			}
			match := true
			for k, v := range t.NodeSelector {
				if n.Labels[k] != v {
					match = false
					break
				}
			}
			if !match {
				continue
			}
			allType := true
			for _, d := range n.GPUDevices {
				if d.Model == nil || !strings.EqualFold(strings.TrimSpace(*d.Model), strings.TrimSpace(t.ProductName)) ||
					d.MemoryTotalBytes == nil || (*d.MemoryTotalBytes != t.MemoryBytes && *d.MemoryTotalBytes != t.NominalMemoryBytes && *d.MemoryTotalBytes != t.VisibleMemoryBytes) {
					allType = false
					break
				}
			}
			if !allType {
				continue
			}
			if n.Allocated == nil || !allocKnown[n.Name] || n.Allocated.GPUCards < 0 {
				unknown = true
				continue
			}
			free := len(n.GPUDevices) - int(n.Allocated.GPUCards)
			if free < 0 {
				free = 0
			}
			if best == nil || free > *best {
				v := free
				best = &v
			}
		}
		if best != nil && !unknown {
			out[t.TypeID] = best
		}
	}
	return out
}

func parseRFC3339(v *string) time.Time {
	if v == nil {
		return time.Time{}
	}
	t, _ := time.Parse(time.RFC3339, *v)
	return t
}

func (s *Server) handleListGPUTypes(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	items, err := s.Store.ListGPUTypes(r.Context())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if items == nil {
		items = []model.GPUType{}
	}
	maxNode := s.maxSingleNodeByType(r.Context(), items)
	for i := range items {
		items[i].MaxSingleNode = maxNode[items[i].TypeID]
	}
	tiers := map[string]model.TierCapacity{
		"standard": model.CapacityForTier(items, "standard"),
		"premium":  model.CapacityForTier(items, "premium"),
	}
	writeJSON(w, http.StatusOK, map[string]any{"items": items, "tiers": tiers})
}
