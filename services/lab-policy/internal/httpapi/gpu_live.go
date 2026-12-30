package httpapi

import (
	"net/http"
	"sort"
	"time"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/resources"
	"lab.internal/lab-policy/internal/store"
)

// No embedded upstream objects. In particular, controller IDs, selectors,
// namespaces, workload names and raw device UUIDs stay inside Policy.
type gpuLiveView struct {
	AsOf    time.Time       `json:"as_of"`
	Queue   []store.GPUWait `json:"queue"`
	Cluster *gpuCluster     `json:"cluster"`
}

type gpuCluster struct {
	FreshUntil time.Time     `json:"fresh_until"`
	Nodes      []gpuLiveNode `json:"nodes"`
}

type gpuLiveNode struct {
	assignmentAt     time.Time
	Name             string          `json:"name"`
	State            string          `json:"state"`
	Allocatable      int64           `json:"allocatable"`
	Allocated        *int64          `json:"allocated"`
	AllocationsUntil *time.Time      `json:"allocations_until"`
	SampleAt         *string         `json:"sample_at"`
	SampleUntil      *time.Time      `json:"sample_until"`
	AssignmentUntil  *time.Time      `json:"assignment_until"`
	Complete         bool            `json:"complete"`
	Devices          []gpuLiveDevice `json:"devices"`
}

type gpuLiveDevice struct {
	deviceKey   string
	Index       int                `json:"index"`
	Model       *string            `json:"model"`
	Utilization *float64           `json:"utilization_percent"`
	MemoryUsed  *int64             `json:"memory_used_bytes"`
	MemoryTotal *int64             `json:"memory_total_bytes"`
	Allocation  string             `json:"allocation"`
	Occupant    *store.GPUOccupant `json:"occupant,omitempty"`
}

func (s *Server) handleGPUActivity(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	noStore(w)
	if !s.requireAdmin(w, r, id) {
		return
	}
	if r.URL.RawQuery != "" {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "unexpected activity filters"))
		return
	}
	// Read inventory first. Never hold a database snapshot across an RPC.
	// Queue status is independently useful when telemetry is unavailable.
	snapshot, resourceErr := s.readResourceSnapshot(r.Context())
	now := s.now()
	activity, err := s.Store.GPUActivity(r.Context(), now)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	result := gpuLiveView{AsOf: now, Queue: activity.Queue}
	if resourceErr == nil {
		result.Cluster = projectCluster(snapshot, activity, now)
	}
	writeJSON(w, http.StatusOK, result)
}

func freshThrough(now time.Time, all ...sourceStatus) *time.Time {
	var cutoff time.Time
	for _, src := range all {
		if src.Status != "fresh" || src.ObservedAt == nil || src.FreshUntil == nil {
			return nil
		}
		at, err := time.Parse(time.RFC3339, *src.ObservedAt)
		if err != nil || at.After(now.Add(5*time.Second)) {
			return nil
		}
		end, err := time.Parse(time.RFC3339, *src.FreshUntil)
		if err != nil || !now.Before(end) {
			return nil
		}
		if cutoff.IsZero() || end.Before(cutoff) {
			cutoff = end
		}
	}
	return &cutoff
}

func projectCluster(snap *resourceSnapshot, active store.GPUActivity, now time.Time) *gpuCluster {
	until := freshThrough(now, snap.Sources.Inventory)
	if until == nil {
		return nil
	}
	fleet := &gpuCluster{FreshUntil: *until, Nodes: []gpuLiveNode{}}
	ids := map[string]int{}
	for _, n := range snap.Nodes {
		for _, d := range n.GPUDevices {
			if d.UUID != nil {
				ids[*d.UUID]++
			}
		}
	}
	for _, n := range snap.Nodes {
		if n.Role != "compute" {
			continue
		}
		expires := freshThrough(now, n.Sources.Inventory)
		if expires == nil {
			return nil
		}
		if expires.Before(fleet.FreshUntil) {
			fleet.FreshUntil = *expires
		}
		out := gpuLiveNode{Name: n.Name, State: "ready", Allocatable: n.Allocatable.GPUCards, Devices: []gpuLiveDevice{}}
		switch {
		case n.Ready == nil || n.WorkspaceEligible == nil:
			out.State = "unknown"
		case !*n.Ready:
			out.State = "unready"
		case n.Cordoned || !*n.WorkspaceEligible:
			out.State = "paused"
		}
		if end := freshThrough(now, snap.Sources.Allocations, n.Sources.Allocations); end != nil && n.Allocated != nil {
			out.AllocationsUntil = end
			out.Allocated = &n.Allocated.GPUCards
		}
		if end := freshThrough(now, n.Sources.GPUTelemetry); end != nil {
			out.SampleUntil = end
			out.SampleAt = n.Sources.GPUTelemetry.ObservedAt
			out.Complete = n.GPUDevicesComplete && n.PhysicalGPUCount != nil && *n.PhysicalGPUCount == int64(len(n.GPUDevices))
			for _, d := range n.GPUDevices {
				var key string
				if d.UUID != nil && ids[*d.UUID] == 1 {
					key = *d.UUID
				}
				out.Devices = append(out.Devices, gpuLiveDevice{deviceKey: key, Index: d.Index, Model: d.Model, Utilization: d.UtilizationPercent,
					MemoryUsed: d.MemoryUsedBytes, MemoryTotal: d.MemoryTotalBytes, Allocation: "unknown"})
			}
			out.assign(n, active, ids, now)
			sort.Slice(out.Devices, func(i, j int) bool { return out.Devices[i].Index < out.Devices[j].Index })
		}
		fleet.Nodes = append(fleet.Nodes, out)
	}
	if int64(len(fleet.Nodes)) != snap.Summary.NodeCount {
		return nil
	}
	sort.Slice(fleet.Nodes, func(i, j int) bool { return fleet.Nodes[i].Name < fleet.Nodes[j].Name })
	return fleet
}

// Allocation counts can advance ahead of the device plugin. If the two
// samples disagree, keep the node count and metrics but do not guess which
// device is idle or assign an old occupant to a newly started job.
func (out *gpuLiveNode) assign(n resourceNode, active store.GPUActivity, ids map[string]int, now time.Time) {
	if !out.Complete || out.Allocated == nil {
		return
	}
	assignments, at := resources.ReadAssignments(n.GPUAssignment, now)
	end := at.Add(2 * time.Minute)
	if at.After(now.Add(5*time.Second)) || !end.After(now) || len(assignments) != len(out.Devices) {
		return
	}
	counts := map[string]int64{}
	var assigned int64
	for _, d := range n.GPUDevices {
		if d.UUID == nil || *d.UUID == "" || ids[*d.UUID] != 1 {
			return
		}
		item, ok := assignments[*d.UUID]
		if !ok || item.Allocation == "unknown" {
			return
		}
		if item.Allocation == "allocated" {
			assigned++
			if item.Pod != nil {
				counts[item.Pod.UID]++
			}
		}
	}
	if assigned != *out.Allocated {
		return
	}
	out.AssignmentUntil = &end
	out.assignmentAt = at
	pods := gpuPodEvidence(n.GPUPods)
	for i, d := range n.GPUDevices {
		item := assignments[*d.UUID]
		out.Devices[i].Allocation = item.Allocation
		if item.Pod == nil || item.Pod.UID == "" {
			continue
		}
		p, ok := pods[item.Pod.UID]
		if ok && p.Node == n.Name && p.Namespace == item.Pod.Namespace && counts[p.PodUID] == p.GPUCards {
			out.Devices[i].Occupant = active.Occupant(p)
		}
	}
}
