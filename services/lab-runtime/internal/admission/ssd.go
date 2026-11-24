package admission

import (
	"fmt"

	"lab.example.org/lab-runtime/internal/decision"
)

// ssdViolations enforces the R16 mount and identity rules. It is deliberately
// independent of a particular template: it looks at the final PodSpec.
func ssdViolations(w *Workload, c decision.Constraints) []Violation {
	var out []Violation
	add := func(rule, field, msg string, args ...any) {
		out = append(out, Violation{Rule: rule, Field: field, Message: fmt.Sprintf(msg, args...)})
	}
	if c.SSD == nil {
		return nil
	}
	spec := w.PodSpec

	viaSSD := false
	for i, volume := range spec.Volumes {
		field := fmt.Sprintf("spec.volumes[%d]", i)
		if _, ok := volume["hostPath"]; ok {
			add(RuleVolumeType, field, "host paths are not allowed")
		}
		if _, ok := volume["nfs"]; ok {
			add(RuleVolumeType, field, "inline NFS volumes are not allowed; mount the owner's PVC")
		}
		pvc, _ := volume["persistentVolumeClaim"].(map[string]any)
		claim, _ := pvc["claimName"].(string)
		if pvc != nil {
			if claim == "" {
				add(RuleVolumeClaim, field, "an empty claim name is not allowed")
				continue
			}
			if c.SSD != nil && claim == c.SSD.Claim {
				viaSSD = true
				if !c.SSD.Ready && c.SSD.Status != "READY" {
					add(RuleVolumeClaim, field, "the SSD space is not READY")
				}
				if c.SSD.OwnerID == "" || w.PodLabels["lab.example/owner-id"] != c.SSD.OwnerID {
					add(RuleVolumeClaim, field, "the SSD claim does not belong to this owner")
				}
				if c.SSD.UID <= 0 || c.SSD.GID <= 0 {
					add(RuleVolumeClaim, field, "the SSD identity is incomplete")
				}
				continue
			}
			allowed := false
			for _, other := range c.VolumeClaims {
				if claim == other {
					allowed = true
					break
				}
			}
			if !allowed {
				add(RuleVolumeClaim, field, "claim %q is not bound to this workspace", claim)
			}
		}
	}
	if !viaSSD {
		return out
	}

	ssd := c.SSD
	// Kubernetes effective identity: a container that does not set these fields
	// inherits the Pod securityContext. Only an explicit override is checked
	// against the registered identity; a missing final value is rejected.
	pod := spec.SecurityContext
	effectiveInt := func(containerValue *int64) *int64 {
		if containerValue != nil {
			return containerValue
		}
		if pod != nil && pod.RunAsUser != nil {
			return pod.RunAsUser
		}
		return nil
	}
	effectiveGroup := func(containerValue *int64) *int64 {
		if containerValue != nil {
			return containerValue
		}
		if pod != nil && pod.RunAsGroup != nil {
			return pod.RunAsGroup
		}
		return nil
	}
	effectiveNonRoot := func(containerValue *bool) *bool {
		if containerValue != nil {
			return containerValue
		}
		if pod != nil && pod.RunAsNonRoot != nil {
			return pod.RunAsNonRoot
		}
		return nil
	}
	effectiveGroups := func(containerGroups []int64) []int64 {
		if len(containerGroups) > 0 {
			return containerGroups
		}
		if pod != nil {
			return pod.SupplementalGroups
		}
		return nil
	}
	checkContainer := func(kind string, containers []Container) {
		for i, container := range containers {
			field := fmt.Sprintf("spec.%s[%d].securityContext", kind, i)
			sc := container.SecurityContext
			if sc == nil {
				add(RuleNonRoot, field, "missing securityContext")
				continue
			}
			if sc.Privileged == nil || *sc.Privileged {
				add(RulePrivileged, field, "privileged containers are not allowed")
			}
			if sc.AllowPrivilegeEscalation == nil || *sc.AllowPrivilegeEscalation {
				add(RuleNonRoot, field, "allowPrivilegeEscalation must be false")
			}
			if nonRoot := effectiveNonRoot(sc.RunAsNonRoot); nonRoot == nil || !*nonRoot {
				add(RuleNonRoot, field, "runAsNonRoot must be true")
			}
			if user := effectiveInt(sc.RunAsUser); user == nil || *user != ssd.UID {
				add(RuleNonRoot, field, "effective runAsUser must be the registered SSD uid %d", ssd.UID)
			}
			if group := effectiveGroup(sc.RunAsGroup); group == nil || *group != ssd.GID {
				add(RuleNonRoot, field, "effective runAsGroup must be the registered SSD gid %d", ssd.GID)
			}
			if groups := effectiveGroups(sc.SupplementalGroups); len(groups) > 0 && (len(groups) != 1 || groups[0] != ssd.GID) {
				add(RuleNonRoot, field, "supplemental groups may only repeat the registered SSD gid")
			}
			if sc.Capabilities == nil || !onlyDropsAll(sc.Capabilities) {
				add(RuleCapabilities, field, "capabilities must only drop ALL")
			}
		}
	}
	checkContainer("containers", spec.Containers)
	checkContainer("initContainers", spec.InitContainers)
	checkContainer("ephemeralContainers", spec.EphemeralContainers)

	if pod := spec.SecurityContext; pod != nil {
		if pod.RunAsUser != nil && *pod.RunAsUser != ssd.UID {
			add(RuleNonRoot, "spec.securityContext", "pod runAsUser must match the registered SSD uid")
		}
		if pod.RunAsGroup != nil && *pod.RunAsGroup != ssd.GID {
			add(RuleNonRoot, "spec.securityContext", "pod runAsGroup must match the registered SSD gid")
		}
		if len(pod.SupplementalGroups) > 0 && (len(pod.SupplementalGroups) != 1 || pod.SupplementalGroups[0] != ssd.GID) {
			add(RuleNonRoot, "spec.securityContext", "pod supplemental groups may only repeat the registered SSD gid")
		}
		if pod.FSGroup != nil && *pod.FSGroup != ssd.GID {
			add(RuleNonRoot, "spec.securityContext", "pod fsGroup must match the registered SSD gid")
		}
	}
	return out
}

func onlyDropsAll(c *Capabilities) bool {
	if len(c.Add) > 0 {
		return false
	}
	for _, drop := range c.Drop {
		if drop == "ALL" {
			return true
		}
	}
	return false
}
