package admission

import (
	"context"

	"lab.example.org/lab-runtime/internal/decision"
)

// workspaceRequest describes the entire workload using the same resource
// accounting used to enforce the final decision.
func workspaceRequest(req *admissionRequest, workload *Workload) (decision.Request, error) {
	totals, _, err := workload.Totals()
	if err != nil {
		return decision.Request{}, err
	}
	pool, gpuModel := requestedPool(workload.PodSpec.NodeSelector)
	if pool == "" && totals.GPUCount() == 0 {
		// CPU workspaces share the GPU workers without a GPU pool selector.
		pool = PoolCPU
	}
	return decision.Request{
		UID:              req.UID,
		Operation:        req.Operation,
		Kind:             req.Kind.Kind,
		Name:             workload.Name,
		Pool:             pool,
		CPU:              totals.RequestMilliCPU,
		Memory:           totals.RequestMemory,
		EphemeralStorage: 0,
		GPU:              totals.GPUCount(),
		GPUModel:         gpuModel,
		Containers:       len(workload.PodSpec.Containers),
		InitContainers:   len(workload.PodSpec.InitContainers),
		PodLabels:        workload.PodLabels,
	}, nil
}

// reviewWorkspace binds caller, managed owner, workspace and reservation
// before consulting Policy. No rejected preflight consumes a decision.
func (h *Handler) reviewWorkspace(ctx context.Context, req *admissionRequest, resp *admissionResponse, workload *Workload, info namespaceInfo, caller string) *admissionResponse {
	workspaceID, err := h.verifyBinding(ctx, workload, info, caller)
	if err != nil {
		return h.deny(resp, decision.CodeAccessDenied, err.Error())
	}
	instance, err := instanceFromLabels(workload.PodLabels)
	if err != nil {
		return h.deny(resp, decision.CodeAccessDenied, err.Error())
	}

	// Cheap, backend-independent security screening first.
	if violations := staticViolationsForRequest(req, workload, decision.Constraints{PreSecurity: true}, info.Owner, workspaceID); len(violations) > 0 {
		return h.denyViolations(resp, violations)
	}

	// Then the dynamic entitlement check. Failure to obtain a verdict is a
	// denial: the managed path is fail-closed.
	request, err := workspaceRequest(req, workload)
	if err != nil {
		return h.deny(resp, decision.CodeSecurityRule, err.Error())
	}
	if h.Decisions == nil {
		return h.deny(resp, decision.CodePolicyUnavailable, "no policy backend is configured")
	}
	verdict, err := h.Decisions.Decide(ctx, decision.Subject{
		UserID:        info.Owner,
		Namespace:     req.Namespace,
		WorkspaceID:   workspaceID,
		BuildID:       instance.BuildID,
		ReservationID: instance.ReservationID,
		SpecRevision:  instance.SpecRevision,
	}, request)
	if err != nil {
		return h.deny(resp, decision.CodePolicyUnavailable, "policy backend unavailable: "+err.Error())
	}
	if !verdict.Allow {
		code := verdict.Code
		if code == "" {
			code = decision.CodeAccessDenied
		}
		return h.deny(resp, code, verdict.Reason)
	}

	// Re-run the rules with the backend's constraints so claims, storage
	// classes, GPU models and pod budgets are checked against real records.
	if violations := staticViolationsForRequest(req, workload, verdict.Constraints, info.Owner, workspaceID); len(violations) > 0 {
		return h.denyViolations(resp, violations)
	}

	resp.AuditAnnotations = map[string]string{
		"lab.example/owner-id":     info.Owner,
		"lab.example/workspace-id": workspaceID,
		"lab.example/pool":         request.Pool,
	}
	if verdict.DecisionID != "" {
		resp.AuditAnnotations["lab.example/decision-id"] = verdict.DecisionID
	}
	h.mu.Lock()
	h.allowed++
	h.mu.Unlock()
	return resp
}
