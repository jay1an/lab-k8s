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
		Name               string            `json:"name"`
		Role               string            `json:"role"`
		Ready              bool              `json:"ready"`
		Cordoned           bool              `json:"cordoned"`
		WorkspaceEligible  bool              `json:"workspace_eligible"`
		PhysicalGPUCount   *int              `json:"physical_gpu_count"`
		GPUDevicesComplete bool              `json:"gpu_devices_complete"`
		Labels             map[string]string `json:"labels"`
		Allocated          struct {
			GPUCards int `json:"gpu_cards"`
		} `json:"allocated"`
		Allocatable struct {
			GPUCards int `json:"gpu_cards"`
		} `json:"allocatable"`
		GPUDevices []struct {
			Model            string `json:"model"`
			UUID             string `json:"uuid"`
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
		// A stale/invalid inventory is not evidence for new allocation. Existing
		// reservations are deliberately untouched; only capacity availability is
		// withdrawn until a fresh, verified snapshot arrives.
		if _, err := s.pool.Exec(ctx, `UPDATE gpu_types SET capacity_known=false, available=NULL,
			node_selectors_verified=false, updated_at=$1`, now); err != nil {
			return nil, err
		}
		return map[string]*model.GPUType{}, nil
	}
	observed := *snap.Sources.Inventory.ObservedAt
	if snap.Sources.Allocations.ObservedAt.After(observed) {
		observed = *snap.Sources.Allocations.ObservedAt
	}
	type typePolicy struct {
		selector map[string]string
		whole    bool
		mixed    bool
		verified bool
	}
	policies := map[string]typePolicy{}
	rows, err := s.pool.Query(ctx, `SELECT type_id,node_selector,whole_card,mixed_card_node FROM gpu_types`)
	if err != nil {
		return nil, err
	}
	for rows.Next() {
		var id string
		var raw []byte
		var p typePolicy
		if err := rows.Scan(&id, &raw, &p.whole, &p.mixed); err != nil {
			rows.Close()
			return nil, err
		}
		_ = json.Unmarshal(raw, &p.selector)
		policies[id] = p
	}
	if err := rows.Err(); err != nil {
		rows.Close()
		return nil, err
	}
	rows.Close()
	totals := map[string]int{}
	external := map[string]int{}
	verified := map[string]bool{}
	unsafe := map[string]bool{}
	for _, n := range snap.Nodes {
		if len(n.Labels) == 0 {
			// Without actual node labels this node cannot be a trusted target;
			// if its device list still exposes a known type, reject that type's
			// new allocation rather than letting another sibling hide it.
			for _, dev := range n.GPUDevices {
				if typ := canonicalGPUType(dev.Model, dev.MemoryTotalBytes); typ != "" {
					unsafe[typ] = true
				}
			}
			continue
		}
		deviceTypes := map[string]bool{}
		mixed := false
		uuids := map[string]bool{}
		for _, dev := range n.GPUDevices {
			typ := canonicalGPUType(dev.Model, dev.MemoryTotalBytes)
			if typ == "" {
				mixed = true
				continue
			}
			if dev.UUID == "" || uuids[dev.UUID] {
				mixed = true
				continue
			}
			uuids[dev.UUID] = true
			deviceTypes[typ] = true
		}
		nodeValid := n.Role == "compute" && n.Ready && !n.Cordoned && n.WorkspaceEligible &&
			n.GPUDevicesComplete && n.PhysicalGPUCount != nil && *n.PhysicalGPUCount > 0 &&
			len(n.GPUDevices) == *n.PhysicalGPUCount && n.Allocatable.GPUCards == *n.PhysicalGPUCount &&
			len(deviceTypes) == 1 && !mixed
		for typ, policy := range policies {
			match := len(policy.selector) > 0
			for k, v := range policy.selector {
				if n.Labels[k] != v {
					match = false
					break
				}
			}
			if !match {
				// A node exposing this type under a different/missing selector must
				// not silently remain schedulable through an unverified selector.
				if deviceTypes[typ] {
					unsafe[typ] = true
				}
				continue
			}
			// Every node selected by this label must be a complete, pure, whole
			// card node of the same type. A mixed/incomplete sibling poisons the
			// selector for the whole type.
			if !nodeValid || len(deviceTypes) != 1 || !deviceTypes[typ] || !policy.whole || policy.mixed {
				unsafe[typ] = true
				continue
			}
			verified[typ] = true
			totals[typ] += len(n.GPUDevices)
			external[typ] += n.Allocated.GPUCards
		}
	}
	// Kubernetes allocated GPU cards and the Policy ledger both observe the
	// same managed running Pod. Only COMMITTED reservations represent a Pod
	// already reflected in node allocations; RESERVED (no Pod yet) still
	// occupies capacity separately. Subtract committed managed cards from the
	// external allocation count once, by trusted type/reservation association.
	committed := map[string]int{}
	rows, err = s.pool.Query(ctx, `SELECT r.gpu_type_id, COALESCE(SUM(r.gpu_standard+r.gpu_premium),0)
		FROM reservations r JOIN workspace_bindings b
		  ON b.workspace_id=r.workspace_id AND b.coder_user_id=r.subject_id
		 AND b.build_id=r.build_id AND b.spec_revision=r.spec_revision
		WHERE r.state='COMMITTED' AND r.build_id IS NOT NULL GROUP BY r.gpu_type_id`)
	if err != nil {
		return nil, err
	}
	for rows.Next() {
		var typ string
		var n int
		if err := rows.Scan(&typ, &n); err != nil {
			rows.Close()
			return nil, err
		}
		committed[typ] = n
	}
	if err := rows.Err(); err != nil {
		rows.Close()
		return nil, err
	}
	rows.Close()
	out := map[string]*model.GPUType{}
	for typ := range policies {
		total, present := totals[typ]
		if unsafe[typ] {
			present = false
		}
		if !present || !verified[typ] {
			// A fresh snapshot with no matching ready node makes new GPU
			// admission unavailable; existing holds are preserved.
			if _, err := s.RefreshGPUTypeObserved(ctx, typ, nil, false, observed, now); err != nil {
				return nil, err
			}
			if _, err := s.pool.Exec(ctx, `UPDATE gpu_types SET node_selectors_verified=false WHERE type_id=$1`, typ); err != nil {
				return nil, err
			}
			continue
		}
		t := total
		ext := external[typ] - committed[typ]
		if ext < 0 {
			ext = 0
		}
		gt, err := s.refreshGPUType(ctx, typ, &t, true, observed, now, &ext)
		if err != nil {
			return nil, err
		}
		if verified[typ] {
			if _, err := s.pool.Exec(ctx, `UPDATE gpu_types SET node_selectors_verified=true WHERE type_id=$1`, typ); err != nil {
				return nil, err
			}
			gt.NodeSelectorsVerified = true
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
