package store

import (
	"context"
	"encoding/json"
	"strings"
	"time"

	"lab.internal/lab-policy/internal/model"
)

type resourceSnapshot struct {
	Sources struct {
		Inventory   snapshotSource `json:"inventory"`
		Allocations snapshotSource `json:"allocations"`
	} `json:"sources"`
	Nodes []struct {
		Name               string `json:"name"`
		Role               string `json:"role"`
		Ready              bool   `json:"ready"`
		Cordoned           bool   `json:"cordoned"`
		WorkspaceEligible  bool   `json:"workspace_eligible"`
		PhysicalGPUCount   *int   `json:"physical_gpu_count"`
		GPUDevicesComplete bool   `json:"gpu_devices_complete"`
		Allocated          struct {
			GPUCards int `json:"gpu_cards"`
		} `json:"allocated"`
		GPUDevices []struct {
			Model            string `json:"model"`
			MemoryTotalBytes int64  `json:"memory_total_bytes"`
		} `json:"gpu_devices"`
	} `json:"nodes"`
}
type snapshotSource struct {
	Status     string     `json:"status"`
	ObservedAt *time.Time `json:"observed_at"`
	FreshUntil *time.Time `json:"fresh_until"`
}

// RefreshGPUFromSnapshot derives exact-type capacity from the trusted Resources
// snapshot. It only counts ready, eligible, fully enumerated compute nodes and
// subtracts platform holds once. Unknown/incomplete sources produce known=false.
func (s *PG) RefreshGPUFromSnapshot(ctx context.Context, raw json.RawMessage, now time.Time) (map[string]*model.GPUType, error) {
	var snap resourceSnapshot
	if err := json.Unmarshal(raw, &snap); err != nil {
		return nil, model.NewError(model.CodeValidationFailed, "invalid resources snapshot")
	}
	if snap.Sources.Inventory.Status != "fresh" || snap.Sources.Allocations.Status != "fresh" ||
		snap.Sources.Inventory.ObservedAt == nil || snap.Sources.Allocations.ObservedAt == nil ||
		snap.Sources.Inventory.FreshUntil == nil || snap.Sources.Allocations.FreshUntil == nil ||
		now.After(*snap.Sources.Inventory.FreshUntil) || now.After(*snap.Sources.Allocations.FreshUntil) {
		return map[string]*model.GPUType{}, nil
	}
	observed := *snap.Sources.Inventory.ObservedAt
	if snap.Sources.Allocations.ObservedAt.After(observed) {
		observed = *snap.Sources.Allocations.ObservedAt
	}
	totals := map[string]int{}
	external := map[string]int{}
	for _, n := range snap.Nodes {
		if n.Role != "compute" || !n.Ready || n.Cordoned || !n.WorkspaceEligible || !n.GPUDevicesComplete {
			continue
		}
		seen := map[string]bool{}
		mixed := false
		for _, dev := range n.GPUDevices {
			typ := canonicalGPUType(dev.Model, dev.MemoryTotalBytes)
			if typ == "" {
				mixed = true
				continue
			}
			seen[typ] = true
		}
		if len(seen) != 1 || mixed {
			// Unknown model or more than one type on this node has no precise
			// per-device assignment support.
			continue
		}
		for typ := range seen {
			totals[typ] += len(n.GPUDevices)
			external[typ] += n.Allocated.GPUCards
		}
	}
	out := map[string]*model.GPUType{}
	rows, err := s.pool.Query(ctx, `SELECT type_id FROM gpu_types`)
	if err != nil {
		return nil, err
	}
	var knownTypes []string
	for rows.Next() {
		var id string
		if err := rows.Scan(&id); err != nil {
			rows.Close()
			return nil, err
		}
		knownTypes = append(knownTypes, id)
	}
	rows.Close()
	for _, typ := range knownTypes {
		total, present := totals[typ]
		if !present {
			// A fresh snapshot with no matching ready node makes new GPU
			// admission unavailable; existing holds are preserved.
			if _, err := s.RefreshGPUTypeObserved(ctx, typ, nil, false, observed, now); err != nil {
				return nil, err
			}
			continue
		}
		t := total
		ext := external[typ]
		gt, err := s.refreshGPUType(ctx, typ, &t, true, observed, now, &ext)
		if err != nil {
			return nil, err
		}
		out[typ] = gt
	}
	return out, nil
}

func canonicalGPUType(modelName string, memory int64) string {
	switch strings.ToLower(strings.TrimSpace(modelName)) {
	case "tesla t4":
		if memory == 16106127360 || memory == 17179869184 {
			return "tesla-t4-16gb"
		}
	}
	return ""
}
