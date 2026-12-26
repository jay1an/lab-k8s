package admission

import (
	"strconv"
	"strings"

	"lab.example.org/lab-runtime/internal/decision"
	"lab.example.org/lab-runtime/internal/project"
)

// nodeNameUpdateAllowed reports whether an UPDATE merely keeps the placement the
// scheduler already recorded. The old object must carry the same trusted owner
// and workspace labels, so a forged old object cannot unlock placement.
func nodeNameUpdateAllowed(req *admissionRequest, w *Workload, owner, workspaceID string) bool {
	if req.Operation != "UPDATE" || w.PodSpec.NodeName == "" || len(req.OldObject) == 0 {
		return false
	}
	old, err := parseObject(&admissionRequest{Kind: req.Kind, Object: req.OldObject, Namespace: req.Namespace, Operation: req.Operation})
	if err != nil {
		return false
	}
	if old.PodSpec.NodeName != w.PodSpec.NodeName {
		return false
	}
	return w.PodLabels[project.OwnerIDLabel] == owner &&
		w.PodLabels[project.WorkspaceIDLabel] == workspaceID &&
		old.PodLabels[project.OwnerIDLabel] == owner &&
		old.PodLabels[project.WorkspaceIDLabel] == workspaceID
}

// revokedBindingUpdate recognizes a trusted binder/Coder metadata UPDATE of an
// existing workspace that still mounts the same exchange claim in the revoked
// phase. It is allowed only when both old and new objects pass the normal
// ready mount/UID/generation-shape checks for the Pod's recorded generation;
// this keeps stop/scale and cleanup possible without allowing a new mount.
func revokedBindingUpdate(req *admissionRequest, w *Workload, c decision.Constraints) bool {
	if req.Operation != "UPDATE" || c.Exchange == nil || c.Exchange.Phase != "revoked" || len(req.OldObject) == 0 {
		return false
	}
	old, err := parseObject(&admissionRequest{Kind: req.Kind, Object: req.OldObject, Namespace: req.Namespace, Operation: req.Operation})
	if err != nil {
		return false
	}
	if w.PodLabels[project.DAVAppLabel] == project.DAVAppValue || old.PodLabels[project.DAVAppLabel] == project.DAVAppValue ||
		w.PodLabels[project.DAVAppLabel] == project.ExchangeBootstrapAppValue || old.PodLabels[project.DAVAppLabel] == project.ExchangeBootstrapAppValue {
		return false
	}
	generationRaw, oldGeneration := w.PodLabels[project.ExchangeGenerationLabel], old.PodLabels[project.ExchangeGenerationLabel]
	if generationRaw == "" || generationRaw != oldGeneration {
		return false
	}
	generation, err := strconv.ParseInt(generationRaw, 10, 64)
	if err != nil || generation < 1 {
		return false
	}
	allow := c
	ex := *c.Exchange
	ex.Phase = "ready"
	ex.Generation = generation
	allow.Exchange = &ex
	return len(exchangeViolations(w, allow)) == 0 && len(exchangeViolations(old, allow)) == 0
}

// staticViolationsForRequest drops only the nodeName violation that a legal
// scheduler-preserving UPDATE would otherwise trip, and the revoked-phase
// mount error for an existing workspace stop/scale update that preserves the
// exact exchange mount and passes the same shape checks as a ready mount.
func staticViolationsForRequest(req *admissionRequest, w *Workload, c decision.Constraints, owner, workspaceID string) []Violation {
	violations := StaticViolations(w, c)
	if revokedBindingUpdate(req, w, c) {
		kept := violations[:0]
		for _, v := range violations {
			if v.Rule == RuleVolumeClaim && v.Field == "spec.volumes" && strings.Contains(v.Message, "is not ready for mounting") {
				continue
			}
			kept = append(kept, v)
		}
		violations = kept
	}
	if !nodeNameUpdateAllowed(req, w, owner, workspaceID) {
		return violations
	}
	kept := violations[:0]
	for _, v := range violations {
		if v.Rule == RuleNodeName && v.Field == "spec.nodeName" {
			continue
		}
		kept = append(kept, v)
	}
	return kept
}
