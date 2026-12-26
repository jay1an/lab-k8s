package admission

import (
	"lab.example.org/lab-runtime/internal/decision"
)

func (h *Handler) reviewSubResource(req *admissionRequest, resp *admissionResponse) *admissionResponse {
	switch req.SubResource {
	case "binding":
		// Only the scheduler may bind a pod to a node; every other caller is
		// attempting to bypass scheduling.
		if req.UserInfo.Username == "system:kube-scheduler" {
			return resp
		}
		return h.deny(resp, decision.CodeSecurityRule, "pod binding is restricted to the scheduler")
	case "ephemeralcontainers":
		if _, _, err := h.classify(req.UserInfo); err == nil && h.AllowHumanAdmins {
			if hasGroup(req.UserInfo.Groups, "system:masters") {
				resp.Warnings = append(resp.Warnings, "ephemeral container injected by a human administrator")
				return resp
			}
		}
		return h.deny(resp, decision.CodeSecurityRule, "workspace pods do not accept debug containers")
	case "scale":
		// Scaling a workspace deployment would run two pods against one budget.
		// Coder never uses the scale subresource, so deny it outright.
		return h.deny(resp, decision.CodeSecurityRule, "workspace workloads may not be scaled through the scale subresource")
	case "status", "eviction", "attach", "exec", "portforward", "log", "proxy":
		return resp
	}
	return resp
}
