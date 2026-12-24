package store

import (
	"context"
	"encoding/json"
	"strconv"
	"strings"

	"github.com/google/uuid"
	"time"

	"lab.internal/lab-policy/internal/model"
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
	GPUPods []struct {
		TrainingID    string `json:"training_id"`
		Node          string `json:"node"`
		PodUID        string `json:"pod_uid"`
		Namespace     string `json:"namespace"`
		WorkspaceID   string `json:"workspace_id"`
		BuildID       string `json:"build_id"`
		ReservationID string `json:"reservation_id"`
		SpecRevision  string `json:"spec_revision"`
		GPUCards      int64  `json:"gpu_cards"`
	} `json:"gpu_pods"`
	GPUDevices []struct {
		Details          *model.GPUDetails `json:"details"`
		Model            string            `json:"model"`
		UUID             string            `json:"uuid"`
		MemoryTotalBytes int64             `json:"memory_total_bytes"`
	} `json:"gpu_devices"`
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
	countedNode := map[string]map[string]bool{}
	nodes := map[string][]trainingNode{}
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
			len(deviceTypes) == 1 && !mixed && n.Allocated.GPUCards != nil && *n.Allocated.GPUCards >= 0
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
			if !nodeValid || countedNode[typ][n.Name] || len(deviceTypes) != 1 || !deviceTypes[typ] || !policy.whole || policy.mixed {
				unsafe[typ] = true
				continue
			}
			verified[typ] = true
			if countedNode[typ] == nil {
				countedNode[typ] = map[string]bool{}
			}
			countedNode[typ][n.Name] = true
			totals[typ] += len(n.GPUDevices)
			external[typ] += *n.Allocated.GPUCards
			if node, ok := trainingObservation(n, typ, snap.Sources.Inventory, snap.Sources.Allocations, now); ok {
				nodes[typ] = append(nodes[typ], node)
			}
		}
	}
	type committedCard struct {
		id, subject, workspace, build, typ, namespace string
		revision                                      int64
		cards                                         int
	}
	var committed []committedCard
	rows, err = s.pool.Query(ctx, `SELECT r.id,r.subject_id,r.workspace_id,r.build_id,r.spec_revision,r.gpu_type_id,
		r.gpu_standard+r.gpu_premium FROM reservations r JOIN workspace_bindings b
		ON b.workspace_id=r.workspace_id AND b.coder_user_id=r.subject_id
		AND b.build_id=r.build_id AND b.spec_revision=r.spec_revision
		WHERE r.state='COMMITTED' AND r.build_id IS NOT NULL`)
	if err != nil {
		return nil, err
	}
	for rows.Next() {
		var c committedCard
		var id, subject, workspace, build uuid.UUID
		if err := rows.Scan(&id, &subject, &workspace, &build, &c.revision, &c.typ, &c.cards); err != nil {
			rows.Close()
			return nil, err
		}
		c.id, c.subject, c.workspace, c.build = id.String(), subject.String(), workspace.String(), build.String()
		c.namespace = model.NamespaceFor(subject)
		committed = append(committed, c)
	}
	if err := rows.Err(); err != nil {
		rows.Close()
		return nil, err
	}
	rows.Close()
	// A label alone cannot discount an external card. The owner namespace,
	// training ID and the runtime-attested Pod UID must all match.
	type task struct {
		id, owner, pod uuid.UUID
		typ, node      string
		cards          int
	}
	active := map[string]task{}
	rows, err = s.pool.Query(ctx, `SELECT id,owner_id,pod_uid,COALESCE(placement->>'gpu_type_id','tesla-t4-16gb'),
        COALESCE(placement->>'node',''), COALESCE((spec->>'gpu_count')::integer,1)
        FROM training_jobs WHERE phase='train' AND pod_uid IS NOT NULL`)
	if err != nil {
		return nil, err
	}
	for rows.Next() {
		var t task
		if err := rows.Scan(&t.id, &t.owner, &t.pod, &t.typ, &t.node, &t.cards); err != nil {
			rows.Close()
			return nil, err
		}
		active[t.id.String()] = t
	}
	rows.Close()
	if err := rows.Err(); err != nil {
		return nil, err
	}
	matched := map[string]int{}
	for _, n := range snap.Nodes {
		for _, p := range n.GPUPods {
			if p.PodUID == "" || p.Node == "" || p.Node != n.Name || p.GPUCards <= 0 {
				continue
			}
			if p.TrainingID != "" {
				t, ok := active[p.TrainingID]
				if ok && p.PodUID == t.pod.String() && p.GPUCards == int64(t.cards) && (t.node == "" || t.node == n.Name) && p.Namespace == model.NamespaceFor(t.owner) && p.WorkspaceID == "" && countedNode[t.typ][n.Name] {
					external[t.typ] -= t.cards
					for i, node := range nodes[t.typ] {
						if node.Name == n.Name {
							nodes[t.typ][i].Observed = append(node.Observed, t.id)
						}
					}
					delete(active, p.TrainingID)
				}
				continue
			}
			for _, c := range committed {
				if !countedNode[c.typ][n.Name] {
					continue
				}
				if p.ReservationID == c.id && p.WorkspaceID == c.workspace && p.BuildID == c.build &&
					p.SpecRevision == strconv.FormatInt(c.revision, 10) && p.Namespace == c.namespace {
					matched[c.id] += int(p.GPUCards)
					break
				}
			}
		}
	}
	matchedCards := map[string]int{}
	for _, c := range committed {
		m := matched[c.id]
		if m > c.cards {
			m = c.cards
		}
		matchedCards[c.typ] += m
	}
	for typ := range policies {
		external[typ] -= matchedCards[typ]
		if external[typ] < 0 {
			external[typ] = 0
		}
	}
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
		ext := external[typ]
		gt, err := s.refreshGPUType(ctx, typ, &t, true, observed, now, &ext, nodes[typ])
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
	for _, profile := range model.TrainingProfiles() {
		if strings.EqualFold(strings.TrimSpace(modelName), profile.Product) &&
			(memory == int64(profile.VisibleMiB)<<20 || memory == int64(profile.NominalGiB)<<30) {
			return profile.GPUTypeID
		}
	}
	return ""
}
