package store

import (
	"context"
	"encoding/json"
	"strings"
	"time"

	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/resources"
)

type resourceSnapshot struct {
	Sources struct {
		Inventory   snapshotSource `json:"inventory"`
		Allocations snapshotSource `json:"allocations"`
	} `json:"sources"`
	Nodes []snapshotNode `json:"nodes"`
}

type snapshotNode struct {
	Sources struct {
		Telemetry snapshotSource `json:"gpu_telemetry"`
	} `json:"sources"`
	Name               string            `json:"name"`
	Role               string            `json:"role"`
	Ready              bool              `json:"ready"`
	Cordoned           bool              `json:"cordoned"`
	WorkspaceEligible  bool              `json:"workspace_eligible"`
	PhysicalGPUCount   *int              `json:"physical_gpu_count"`
	GPUDevicesComplete bool              `json:"gpu_devices_complete"`
	Labels             map[string]string `json:"labels"`
	Allocated          struct {
		GPUCards    *int   `json:"gpu_cards"`
		CPUMillis   *int64 `json:"cpu_millis"`
		MemoryBytes *int64 `json:"memory_bytes"`
	} `json:"allocated"`
	Allocatable struct {
		CPUMillis   *int64 `json:"cpu_millis"`
		MemoryBytes *int64 `json:"memory_bytes"`
		GPUCards    int    `json:"gpu_cards"`
	} `json:"allocatable"`
	GPUPods       []resources.GPUPod `json:"gpu_pods"`
	GPUAssignment json.RawMessage    `json:"gpu_assignment"`
	GPUDevices    []snapshotCard     `json:"gpu_devices"`
}

type snapshotCard struct {
	Details          *model.GPUDetails `json:"details"`
	Model            string            `json:"model"`
	UUID             string            `json:"uuid"`
	MemoryTotalBytes int64             `json:"memory_total_bytes"`

	// Optional activity must never affect hardware discovery or admission.
	Utilization json.RawMessage `json:"utilization_percent"`
	MemoryUsed  json.RawMessage `json:"memory_used_bytes"`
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
	recorded := false
	defer func() {
		if !recorded {
			s.activity.update(now, nil)
		}
	}()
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
		if _, err := s.pool.Exec(ctx, `UPDATE gpu_types SET capacity_known=false, available=NULL, training_nodes=NULL,
			node_selectors_verified=false, updated_at=$1`, now); err != nil {
			return nil, err
		}
		return map[string]*model.GPUType{}, nil
	}
	observed := *snap.Sources.Inventory.ObservedAt
	if snap.Sources.Allocations.ObservedAt.After(observed) {
		observed = *snap.Sources.Allocations.ObservedAt
	}
	inventory, err := s.gpuCatalog(ctx)
	if err != nil {
		return nil, err
	}
	snap.observe(inventory, now)
	idle, err := s.reconcileHolds(ctx, snap, inventory, now)
	if err != nil {
		return nil, err
	}
	out := map[string]*model.GPUType{}
	for typ, fleet := range inventory {
		// Missing, ambiguous or incompatible devices disable admission without
		// releasing any reservation. Save both facts at the same revision.
		var total *int
		if fleet.verified() {
			total = &fleet.total
		}
		gt, err := s.refreshGPUType(ctx, typ, total, total != nil, observed, now, fleet)
		if err != nil {
			return nil, err
		}
		if total != nil {
			out[typ] = gt
		}
	}
	for key := range idle {
		if out[key.typ] == nil {
			delete(idle, key)
		}
	}
	s.activity.update(now, idle)
	recorded = true
	return out, nil
}

// Each catalog entry has its own verified set of nodes. A missing label on
// a sibling or a duplicate physical UUID invalidates that entire selector.
type gpuInventory struct {
	selector              map[string]string
	whole, mixed, invalid bool
	total, external       int
	counted               map[string]bool
	nodes                 []trainingNode
}

func (g *gpuInventory) verified() bool {
	return g != nil && g.total > 0 && !g.invalid
}

func (s *PG) gpuCatalog(ctx context.Context) (map[string]*gpuInventory, error) {
	rows, err := s.pool.Query(ctx, `SELECT type_id,node_selector,whole_card,mixed_card_node FROM gpu_types`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	all := map[string]*gpuInventory{}
	for rows.Next() {
		var id string
		var raw []byte
		g := &gpuInventory{counted: map[string]bool{}}
		if err := rows.Scan(&id, &raw, &g.whole, &g.mixed); err != nil {
			return nil, err
		}
		g.invalid = json.Unmarshal(raw, &g.selector) != nil || len(g.selector) == 0 || !g.whole || g.mixed
		all[id] = g
	}
	return all, rows.Err()
}

func (g *gpuInventory) selects(labels map[string]string) bool {
	for k, expected := range g.selector {
		if v, ok := labels[k]; !ok || v != expected {
			return false
		}
	}
	return true
}

func (snap resourceSnapshot) observe(inventory map[string]*gpuInventory, now time.Time) {
	seen := map[string]string{}
	for _, n := range snap.Nodes {
		deviceTypes := map[string]bool{}
		valid := n.Name != "" && n.Role == "compute" && n.Ready && !n.Cordoned && n.WorkspaceEligible &&
			n.GPUDevicesComplete && n.PhysicalGPUCount != nil && *n.PhysicalGPUCount > 0 &&
			len(n.GPUDevices) == *n.PhysicalGPUCount && n.Allocatable.GPUCards == *n.PhysicalGPUCount &&
			n.Allocated.GPUCards != nil && *n.Allocated.GPUCards >= 0 && *n.Allocated.GPUCards <= n.Allocatable.GPUCards
		for _, dev := range n.GPUDevices {
			typ := canonicalGPUType(dev.Model, dev.MemoryTotalBytes)
			deviceTypes[typ] = true
			id := strings.ToLower(strings.TrimSpace(dev.UUID))
			if prev, found := seen[id]; found {
				if other := inventory[prev]; other != nil {
					other.invalid = true
				}
				valid = false
			}
			if id == "" || typ == "" {
				valid = false
			}
			seen[id] = typ
		}
		for typ, g := range inventory {
			if g.invalid {
				continue
			}
			if !g.selects(n.Labels) {
				g.invalid = deviceTypes[typ]
				continue
			}
			if !valid || g.counted[n.Name] || len(deviceTypes) != 1 || !deviceTypes[typ] {
				g.invalid = true
				continue
			}
			g.counted[n.Name] = true
			g.total += len(n.GPUDevices)
			g.external += *n.Allocated.GPUCards
			if node, ok := trainingObservation(n, typ, snap.Sources.Inventory, snap.Sources.Allocations, now); ok {
				g.nodes = append(g.nodes, node)
			}
		}
	}
}

func canonicalGPUType(modelName string, memory int64) string {
	for _, profile := range model.TrainingProfiles() {
		if strings.EqualFold(strings.TrimSpace(modelName), profile.Product) &&
			(memory == int64(profile.VisibleMiB)<<20 || memory == int64(profile.NominalGiB)<<30) {
			return profile.GPUTypeID
		}
	}
	return ""
}
