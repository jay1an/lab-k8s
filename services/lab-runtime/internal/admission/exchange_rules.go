package admission

import (
	"fmt"
	"strconv"
	"strings"

	"lab.example.org/lab-runtime/internal/decision"
	"lab.example.org/lab-runtime/internal/exchangevolume/binding"
	"lab.example.org/lab-runtime/internal/project"
)

// exchangeViolations binds the exchange claim, mount path, generation and
// identity. DAV has its own operator path in reviewExchangeDAV.
func exchangeViolations(w *Workload, c decision.Constraints) []Violation {
	if w.PodLabels[project.DAVAppLabel] == project.DAVAppValue {
		return nil
	}
	var out []Violation
	add := func(rule, field, format string, args ...any) {
		out = append(out, Violation{Rule: rule, Field: field, Message: fmt.Sprintf(format, args...)})
	}
	hasClaim := false
	for i, volume := range w.PodSpec.Volumes {
		if _, ok := volume["secret"]; ok && c.Exchange != nil {
			add(RuleVolumeType, fmt.Sprintf("spec.volumes[%d]", i), "workspace may not read exchange service credentials")
		}
		pvc, _ := volume["persistentVolumeClaim"].(map[string]any)
		claim, _ := pvc["claimName"].(string)
		if strings.HasPrefix(claim, "exchange-") {
			hasClaim = true
		}
	}
	if c.Exchange == nil {
		// PreSecurity runs before the trusted Policy decision. It must not
		// invent an exchange constraint or deny every mount before Policy can
		// supply the owner's binding; the post-decision pass enforces it.
		if hasClaim && !c.PreSecurity {
			add(RuleVolumeClaim, "spec.volumes", "an exchange claim requires a trusted exchange constraint")
		}
		return out
	}
	ex := c.Exchange
	if ex.Claim != "exchange-"+ex.StorageID || len(ex.StorageID) != 32 {
		add(RuleExchangeBinding, "constraints.exchange", "exchange storage_id/claim derivation is invalid")
	}
	if ex.PosixUID < 1000 || ex.PosixUID > 2147483646 {
		add(RuleExchangeBinding, "constraints.exchange.posix_uid", "exchange uid is out of range")
	}
	if ex.CapacityBytes != binding.CapacityBytes || ex.Generation < 1 {
		add(RuleExchangeBinding, "constraints.exchange", "exchange capacity or generation is invalid")
	}
	if ex.Phase != "ready" {
		if hasClaim {
			add(RuleVolumeClaim, "spec.volumes", "exchange phase %q is not ready for mounting", ex.Phase)
		}
		return out
	}
	volumeName := ""
	found := 0
	for i, volume := range w.PodSpec.Volumes {
		pvc, _ := volume["persistentVolumeClaim"].(map[string]any)
		claim, _ := pvc["claimName"].(string)
		if claim != ex.Claim {
			continue
		}
		found++
		name, _ := volume["name"].(string)
		if name != "exchange" {
			add(RuleExchangeBinding, fmt.Sprintf("spec.volumes[%d].name", i), "exchange volume must be named exchange")
		}
		volumeName = name
	}
	if found == 0 {
		add(RuleVolumeClaim, "spec.volumes", "the ready exchange claim %q must be mounted", ex.Claim)
	} else if found > 1 {
		add(RuleVolumeClaim, "spec.volumes", "exchange claim must be declared exactly once")
	} else {
		regularMounts := 0
		otherMounts := 0
		for i, container := range w.PodSpec.Containers {
			for j, mount := range container.VolumeMounts {
				field := fmt.Sprintf("spec.containers[%d](%s).volumeMounts[%d]", i, container.Name, j)
				if mount.Name != volumeName && mount.MountPath == "/exchange" {
					add(RuleVolumeClaim, field, "another volume may not replace /exchange")
				}
				if mount.Name != volumeName {
					continue
				}
				regularMounts++
				if mount.MountPath != "/exchange" || mount.ReadOnly {
					add(RuleVolumeClaim, field, "exchange must be mounted read-write only at /exchange")
				}
				if mount.SubPath != "files" || mount.SubPathExpr != "" {
					add(RuleVolumeClaim, field, "exchange must use subPath=files; subPathExpr and root mounts are forbidden")
				}
			}
		}
		for _, group := range [][]Container{w.PodSpec.InitContainers, w.PodSpec.EphemeralContainers} {
			for i, container := range group {
				for j, mount := range container.VolumeMounts {
					if mount.Name == volumeName || mount.MountPath == "/exchange" {
						otherMounts++
						add(RuleVolumeClaim, fmt.Sprintf("spec.initContainers[%d](%s).volumeMounts[%d]", i, container.Name, j), "exchange may only be mounted by a main container")
					}
				}
			}
		}
		if regularMounts == 0 && otherMounts == 0 {
			add(RuleVolumeClaim, "spec.volumes", "declared exchange claim is not mounted by any main container")
		} else if regularMounts != 1 || otherMounts != 0 {
			add(RuleVolumeClaim, "spec.containers[].volumeMounts", "exchange must have exactly one read-write main-container mount")
		}
	}
	if w.PodLabels[project.StorageIDLabel] != ex.StorageID {
		add(RuleExchangeBinding, "spec.containers[].env", "workload exchange storage-id label does not match")
	}
	if w.PodLabels[project.ExchangeGenerationLabel] != strconv.FormatInt(ex.Generation, 10) {
		add(RuleExchangeBinding, "spec.containers[].env", "workload exchange generation label does not match")
	}
	podSC := w.PodSpec.SecurityContext
	effectiveUser := func(sc *SecurityContext) *int64 {
		if sc != nil && sc.RunAsUser != nil {
			return sc.RunAsUser
		}
		if podSC != nil {
			return podSC.RunAsUser
		}
		return nil
	}
	effectiveGroup := func(sc *SecurityContext) *int64 {
		if sc != nil && sc.RunAsGroup != nil {
			return sc.RunAsGroup
		}
		if podSC != nil {
			return podSC.RunAsGroup
		}
		return nil
	}
	for _, group := range [][]Container{w.PodSpec.Containers, w.PodSpec.InitContainers, w.PodSpec.EphemeralContainers} {
		for i, container := range group {
			sc := container.SecurityContext
			if sc == nil {
				add(RuleNonRoot, fmt.Sprintf("spec.containers[%d].securityContext", i), "missing securityContext")
				continue
			}
			if ex.PosixUID > 0 && (effectiveUser(sc) == nil || *effectiveUser(sc) != ex.PosixUID) {
				add(RuleNonRoot, fmt.Sprintf("spec.containers[%d].securityContext", i), "effective runAsUser must be the exchange uid %d", ex.PosixUID)
			}
			expectedGroup := ex.PosixUID
			if c.HomeGID > 0 {
				expectedGroup = c.HomeGID
			}
			if expectedGroup > 0 && (effectiveGroup(sc) == nil || *effectiveGroup(sc) != expectedGroup) {
				add(RuleNonRoot, fmt.Sprintf("spec.containers[%d].securityContext", i), "effective runAsGroup must be the Home gid %d", expectedGroup)
			}
			if sc.RunAsNonRoot == nil || !*sc.RunAsNonRoot {
				add(RuleNonRoot, fmt.Sprintf("spec.containers[%d].securityContext", i), "runAsNonRoot must be true")
			}
			if sc.AllowPrivilegeEscalation == nil || *sc.AllowPrivilegeEscalation {
				add(RuleNonRoot, fmt.Sprintf("spec.containers[%d].securityContext", i), "allowPrivilegeEscalation must be false")
			}
		}
	}
	return out
}
