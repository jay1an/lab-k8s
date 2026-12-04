package httpapi

import (
	"context"
	"encoding/json"
	"strings"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
)

type gpuAssignmentItem struct {
	GPUUID     string `json:"gpu_uuid"`
	Allocation string `json:"allocation"`
	Pod        *struct {
		Namespace string `json:"namespace"`
		Name      string `json:"name"`
		UID       string `json:"uid"`
		Container string `json:"container"`
	} `json:"pod"`
}

type gpuAssignmentDoc struct {
	ObservedAt string              `json:"observed_at"`
	Status     string              `json:"status"`
	Items      []gpuAssignmentItem `json:"items"`
}

type gpuPodEvidence struct {
	Node          string `json:"node"`
	PodUID        string `json:"pod_uid"`
	Namespace     string `json:"namespace"`
	WorkspaceID   string `json:"workspace_id"`
	BuildID       string `json:"build_id"`
	ReservationID string `json:"reservation_id"`
	SpecRevision  string `json:"spec_revision"`
}

func tierLabel(tier string) string {
	switch tier {
	case "standard":
		return "标准"
	case "premium":
		return "高性能"
	default:
		return "未分类"
	}
}

func (s *Server) decorateGPUAssignments(ctx context.Context, snap *resourceSnapshot, id *auth.Identity) {
	types, _ := s.Store.ListGPUTypes(ctx)
	for ni := range snap.Nodes {
		n := &snap.Nodes[ni]
		pods := map[string]gpuPodEvidence{}
		for _, raw := range n.GPUPods {
			var p gpuPodEvidence
			if json.Unmarshal(raw, &p) == nil && p.PodUID != "" {
				pods[p.PodUID] = p
			}
		}
		assign := map[string]gpuAssignmentItem{}
		bad := map[string]bool{}
		haveAssignment := len(n.GPUAssignment) > 0 && string(n.GPUAssignment) != "null"
		fresh := false
		if haveAssignment {
			var doc gpuAssignmentDoc
			if err := json.Unmarshal(n.GPUAssignment, &doc); err == nil && doc.Status == "fresh" {
				at, err := time.Parse(time.RFC3339, doc.ObservedAt)
				if err == nil && !at.After(s.now().UTC().Add(2*time.Minute)) && s.now().UTC().Sub(at) <= 2*time.Minute {
					fresh = true
				}
			}
			if err := json.Unmarshal(n.GPUAssignment, &doc); err == nil {
				for _, item := range doc.Items {
					if item.GPUUID == "" {
						continue
					}
					if _, ok := assign[item.GPUUID]; ok {
						bad[item.GPUUID] = true
						continue
					}
					if item.Allocation != "allocated" && item.Allocation != "unallocated" && item.Allocation != "unknown" {
						bad[item.GPUUID] = true
						continue
					}
					assign[item.GPUUID] = item
				}
			}
		}
		for di := range n.GPUDevices {
			d := &n.GPUDevices[di]
			// Never trust an upstream-supplied workspace name.
			d.WorkspaceName = nil
			if d.Model != nil {
				for _, t := range types {
					if strings.EqualFold(strings.TrimSpace(*d.Model), strings.TrimSpace(t.ProductName)) &&
						d.MemoryTotalBytes != nil && (*d.MemoryTotalBytes == t.MemoryBytes || *d.MemoryTotalBytes == t.NominalMemoryBytes || *d.MemoryTotalBytes == t.VisibleMemoryBytes) {
						v := tierLabel(t.Tier)
						d.PermissionLabel = &v
						break
					}
				}
				if d.PermissionLabel == nil {
					v := "未分类"
					d.PermissionLabel = &v
				}
			}
			if !haveAssignment {
				continue
			}
			if d.UUID == nil || *d.UUID == "" || !fresh || bad[*d.UUID] {
				d.Allocation = "unknown"
				continue
			}
			item, ok := assign[*d.UUID]
			if !ok {
				d.Allocation = "unknown"
				continue
			}
			d.Allocation = item.Allocation
			if item.Pod == nil || item.Pod.UID == "" {
				continue
			}
			p, ok := pods[item.Pod.UID]
			if !ok || p.Node != "" && p.Node != n.Name || p.Namespace != item.Pod.Namespace {
				continue
			}
			wsID, err := uuid.Parse(p.WorkspaceID)
			if err != nil {
				continue
			}
			b, err := s.Store.LatestBinding(ctx, wsID)
			if err != nil || b.CoderUserID == uuid.Nil || b.Namespace != p.Namespace || b.BuildID == nil ||
				b.BuildID.String() != p.BuildID {
				continue
			}
			if !id.IsAdmin && id.SubjectID != b.CoderUserID {
				continue
			}
			if b.WorkspaceName != "" {
				name := b.WorkspaceName
				d.WorkspaceName = &name
			}
		}
	}
}
