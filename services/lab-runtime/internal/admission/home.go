package admission

import (
	"fmt"

	"lab.example.org/lab-runtime/internal/decision"
)

// homeViolations binds the Longhorn Home claim to the registered identity. The
// claim name is also added to the volume allowlist by StaticViolations.
func homeViolations(w *Workload, c decision.Constraints) []Violation {
	if c.HomeClaim == "" {
		return nil
	}
	var out []Violation
	add := func(rule, field, format string, args ...any) {
		out = append(out, Violation{Rule: rule, Field: field, Message: fmt.Sprintf(format, args...)})
	}
	found := false
	for i, volume := range w.PodSpec.Volumes {
		pvc, _ := volume["persistentVolumeClaim"].(map[string]any)
		claim, _ := pvc["claimName"].(string)
		if claim == c.HomeClaim {
			found = true
		}
		if pvc != nil && claim != "" && claim != c.HomeClaim {
			allowed := false
			for _, other := range c.VolumeClaims {
				if claim == other {
					allowed = true
				}
			}
			// Public datasets/models are approved through the separate
			// server-controlled public_volume_claims, never the general list.
			for _, other := range c.PublicVolumeClaims {
				if claim == other {
					allowed = true
				}
			}
			if !allowed {
				add(RuleVolumeClaim, fmt.Sprintf("spec.volumes[%d]", i), "claim %q is not bound to this workspace", claim)
			}
		}
	}
	if !found {
		add(RuleVolumeClaim, "spec.volumes", "the owner's Home claim %q must be mounted", c.HomeClaim)
	}
	pod := w.PodSpec.SecurityContext
	effectiveUser := func(sc *SecurityContext) *int64 {
		if sc != nil && sc.RunAsUser != nil {
			return sc.RunAsUser
		}
		if pod != nil {
			return pod.RunAsUser
		}
		return nil
	}
	effectiveGroup := func(sc *SecurityContext) *int64 {
		if sc != nil && sc.RunAsGroup != nil {
			return sc.RunAsGroup
		}
		if pod != nil {
			return pod.RunAsGroup
		}
		return nil
	}
	check := func(kind string, containers []Container) {
		for i, container := range containers {
			field := fmt.Sprintf("spec.%s[%d].securityContext", kind, i)
			sc := container.SecurityContext
			if sc == nil {
				add(RuleNonRoot, field, "missing securityContext")
				continue
			}
			if c.HomeUID > 0 && (effectiveUser(sc) == nil || *effectiveUser(sc) != c.HomeUID) {
				add(RuleNonRoot, field, "effective runAsUser must be the registered Home uid %d", c.HomeUID)
			}
			if c.HomeGID > 0 && (effectiveGroup(sc) == nil || *effectiveGroup(sc) != c.HomeGID) {
				add(RuleNonRoot, field, "effective runAsGroup must be the registered Home gid %d", c.HomeGID)
			}
			if sc.RunAsNonRoot == nil || !*sc.RunAsNonRoot {
				add(RuleNonRoot, field, "runAsNonRoot must be true")
			}
			if sc.AllowPrivilegeEscalation == nil || *sc.AllowPrivilegeEscalation {
				add(RuleNonRoot, field, "allowPrivilegeEscalation must be false")
			}
			if sc.Privileged != nil && *sc.Privileged {
				add(RulePrivileged, field, "privileged containers are not allowed")
			}
		}
	}
	check("containers", w.PodSpec.Containers)
	check("initContainers", w.PodSpec.InitContainers)
	check("ephemeralContainers", w.PodSpec.EphemeralContainers)
	return out
}
