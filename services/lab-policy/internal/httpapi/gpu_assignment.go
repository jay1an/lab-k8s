package httpapi

import (
	"context"
	"encoding/json"
	"strings"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/resources"
)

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

func gpuPodEvidence(rawPods []json.RawMessage) map[string]resources.GPUPod {
	pods := map[string]resources.GPUPod{}
	for _, raw := range rawPods {
		var p resources.GPUPod
		if json.Unmarshal(raw, &p) == nil && p.PodUID != "" {
			if _, repeated := pods[p.PodUID]; repeated {
				pods[p.PodUID] = resources.GPUPod{}
			} else {
				pods[p.PodUID] = p
			}
		}
	}
	return pods
}

func (s *Server) decorateGPUAssignments(ctx context.Context, snap *resourceSnapshot, id *auth.Identity) {
	types, _ := s.Store.ListGPUTypes(ctx)
	for ni := range snap.Nodes {
		n := &snap.Nodes[ni]
		pods := gpuPodEvidence(n.GPUPods)
		haveAssignment := len(n.GPUAssignment) > 0 && string(n.GPUAssignment) != "null"
		assign, _ := resources.ReadAssignments(n.GPUAssignment, s.now().UTC())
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
			if d.UUID == nil || *d.UUID == "" {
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
			if !ok || p.Node != n.Name || p.Namespace != item.Pod.Namespace {
				continue
			}
			wsID, err := uuid.Parse(p.WorkspaceID)
			if err != nil {
				continue
			}
			b, err := s.Store.LatestBinding(ctx, wsID)
			if err != nil || b == nil || b.CoderUserID == uuid.Nil || b.Namespace != p.Namespace || b.BuildID == nil ||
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
