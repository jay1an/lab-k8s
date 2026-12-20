package admission

import (
	"errors"
	"fmt"
	"math"
	"sort"
	"strconv"
	"strings"

	"lab.example.org/lab-runtime/internal/decision"
	"lab.example.org/lab-runtime/internal/project"
)

// Static rule identifiers. They mirror the security rules in the requirement
// documents and are stable enough to be referenced from audit logs.
const (
	RuleNodeName          = "no-node-name"
	RuleHostAccess        = "no-host-access"
	RuleServiceAccount    = "no-kubernetes-credentials"
	RuleVolumeType        = "volume-type"
	RuleVolumeClaim       = "volume-claim-binding"
	RuleStorageClass      = "storage-class"
	RulePrivileged        = "no-privileged"
	RuleCapabilities      = "capabilities"
	RuleSeccomp           = "seccomp"
	RuleReadOnlyRoot      = "read-only-root"
	RuleNonRoot           = "non-root"
	RuleHostPort          = "no-host-port"
	RuleTolerations       = "tolerations"
	RuleNodeSelector      = "node-selector"
	RuleRuntimeClass      = "runtime-class"
	RuleResources         = "resource-shape"
	RulePodBudget         = "pod-budget"
	RuleReplicaStrategy   = "replica-strategy"
	RulePrivilegedSysctl  = "sysctls"
	RuleUnknownResources  = "unknown-resources"
	RuleWorkspaceBinding  = "workspace-binding"
	RuleWorkloadKind      = "workload-kind"
	RuleOwnerReference    = "owner-reference"
	RuleCaller            = "caller-identity"
	RulePool              = "pool"
	RuleFractionalGPU     = "fractional-gpu"
	RuleUnsupportedVolume = "unsupported-volume"
	RuleExchangeBinding   = "exchange-binding"
)

const (
	gpuResource            = "nvidia.com/gpu"
	nvidiaRuntime          = "nvidia"
	workspaceNvidiaRuntime = "lab-nvidia-workspace"

	PoolCPU         = "cpu"
	PoolGPUStandard = "gpu-standard"
	PoolGPUPremium  = "gpu-premium"

	nodeRoleLabel      = "lab.example/role"
	nodeRoleCompute    = "compute"
	nodeRoleManagement = "management"
	gpuModelLabel      = "lab.example/gpu-model"
	poolTaintKey       = "lab.example/pool"
	controlPlaneTaint  = "node-role.kubernetes.io/control-plane"
	masterTaint        = "node-role.kubernetes.io/master"
)

// Violation is one failed rule.
type Violation struct {
	Rule    string
	Field   string
	Message string
}

func (v Violation) String() string {
	if v.Field == "" {
		return v.Rule + ": " + v.Message
	}
	return v.Rule + " (" + v.Field + "): " + v.Message
}

// PodDescriptions returns a "pod spec" description of the workload.
func allowedResourceNames() map[string]bool {
	return map[string]bool{
		"cpu":               true,
		"memory":            true,
		"ephemeral-storage": true,
		gpuResource:         true,
	}
}

// StaticViolations checks every rule that does not need the policy backend.
// It is pure, so the webhook and the VAP policies agree on the fixed rules.
func StaticViolations(w *Workload, c decision.Constraints) []Violation {
	var out []Violation
	add := func(rule, field, format string, args ...any) {
		out = append(out, Violation{Rule: rule, Field: field, Message: fmt.Sprintf(format, args...)})
	}
	spec := w.PodSpec

	// --- placement -------------------------------------------------------
	if spec.NodeName != "" {
		add(RuleNodeName, "spec.nodeName", "direct nodeName placement bypasses the scheduler and is forbidden")
	}
	if violations := affinityViolations(spec.Affinity); len(violations) > 0 {
		out = append(out, violations...)
	}

	// --- host namespaces -------------------------------------------------
	if spec.HostNetwork {
		add(RuleHostAccess, "spec.hostNetwork", "hostNetwork is forbidden for workspaces")
	}
	if spec.HostPID {
		add(RuleHostAccess, "spec.hostPID", "hostPID is forbidden for workspaces")
	}
	if spec.HostIPC {
		add(RuleHostAccess, "spec.hostIPC", "hostIPC is forbidden for workspaces")
	}
	if spec.ShareProcessNamespace != nil && *spec.ShareProcessNamespace {
		add(RuleHostAccess, "spec.shareProcessNamespace", "sharing the host PID namespace is forbidden")
	}
	if spec.SecurityContext != nil && len(spec.SecurityContext.Sysctls) > 0 {
		add(RulePrivilegedSysctl, "spec.securityContext.sysctls", "workspaces may not set kernel parameters")
	}

	// --- Kubernetes credentials -----------------------------------------
	if spec.AutomountServiceAccountToken != nil && *spec.AutomountServiceAccountToken {
		add(RuleServiceAccount, "spec.automountServiceAccountToken", "workspace pods must not receive a Kubernetes API token")
	}
	if spec.ServiceAccountName != "" && spec.ServiceAccountName != "default" {
		add(RuleServiceAccount, "spec.serviceAccountName", "only the default service account is allowed in a workspace namespace")
	}
	if spec.PriorityClassName != "" {
		add(RuleServiceAccount, "spec.priorityClassName", "workspace pods may not select a platform priority class")
	}

	// --- volumes ---------------------------------------------------------
	claimAllowlist := toSet(c.VolumeClaims)
	publicClaims := toSet(c.PublicVolumeClaims)
	for claim := range publicClaims {
		claimAllowlist[claim] = true
	}
	if c.HomeClaim != "" {
		claimAllowlist[c.HomeClaim] = true
	}
	if c.SSD != nil && c.SSD.Claim != "" {
		claimAllowlist[c.SSD.Claim] = true
	}
	if c.Exchange != nil && c.Exchange.Claim != "" {
		claimAllowlist[c.Exchange.Claim] = true
	}
	classAllowlist := toSet(c.StorageClasses)
	for i, volume := range spec.Volumes {
		field := fmt.Sprintf("spec.volumes[%d]", i)
		name, _ := volume["name"].(string)
		source, body, ok := volumeSource(volume)
		if !ok {
			add(RuleVolumeType, field, "volume %q has no recognised source", name)
			continue
		}
		switch source {
		case "persistentVolumeClaim":
			claim, _ := body["claimName"].(string)
			if claim == "" {
				add(RuleVolumeClaim, field, "volume %q has an empty claim name", name)
				continue
			}
			if claim == "longhorn-backup" || claim == "platform-backup" || claim == "nas" {
				add(RuleVolumeClaim, field, "backup/whole-NAS claim %q is forbidden", claim)
				continue
			}
			if claim == "models" || claim == "datasets" {
				if !c.PreSecurity && !publicClaims[claim] {
					add(RuleVolumeClaim, field, "public claim %q requires explicit public approval", claim)
					continue
				}
				readOnly, _ := body["readOnly"].(bool)
				if !readOnly {
					add(RuleVolumeClaim, field, "public claim %q must set persistentVolumeClaim.readOnly=true", claim)
				}
			}
			if !c.PreSecurity && strings.HasPrefix(claim, "exchange-") && (c.Exchange == nil || c.Exchange.Claim != claim) {
				add(RuleVolumeClaim, field, "exchange claim %q requires its server-bound exchange constraint", claim)
				continue
			}
			if len(claimAllowlist) > 0 && !claimAllowlist[claim] {
				add(RuleVolumeClaim, field, "claim %q is not bound to this workspace owner", claim)
			}
		case "emptyDir", "configMap", "secret", "downwardAPI", "projected":
			// allowed
		case "ephemeral":
			checkEphemeralVolume(&out, field, name, body, classAllowlist, c.ScratchMaxBytes, c.Strict)
		case "hostPath":
			add(RuleVolumeType, field, "hostPath volume %q is forbidden in workspace namespaces", name)
		default:
			add(RuleVolumeType, field, "volume source %q is not allowed for workspaces", source)
		}
	}

	// Public NFS claims must be mounted read-only from the exact approved
	// claim. W2 supplies PublicVolumeClaims only after server-side approval.
	publicVolumeNames := map[string]bool{}
	for _, volume := range spec.Volumes {
		source, body, ok := volumeSource(volume)
		if ok && source == "persistentVolumeClaim" {
			claim, _ := body["claimName"].(string)
			if publicClaims[claim] {
				name, _ := volume["name"].(string)
				publicVolumeNames[name] = true
			}
		}
	}
	containers := append([]Container(nil), spec.Containers...)
	containers = append(containers, spec.InitContainers...)
	containers = append(containers, spec.EphemeralContainers...)
	for i, container := range containers {
		for j, mount := range container.VolumeMounts {
			if publicVolumeNames[mount.Name] && !mount.ReadOnly {
				add(RuleVolumeClaim, fmt.Sprintf("spec.containers[%d](%s).volumeMounts[%d]", i, container.Name, j),
					"public dataset/model claims must be mounted read-only")
			}
		}
	}

	// --- container security ---------------------------------------------
	podNonRoot := spec.SecurityContext != nil && spec.SecurityContext.RunAsNonRoot != nil && *spec.SecurityContext.RunAsNonRoot
	for i, container := range containers {
		field := fmt.Sprintf("spec.containers[%d](%s)", i, container.Name)
		sc := container.SecurityContext
		if sc == nil {
			add(RulePrivileged, field, "container %q has no securityContext", container.Name)
			continue
		}
		if sc.Privileged != nil && *sc.Privileged {
			add(RulePrivileged, field+".privileged", "privileged containers are forbidden")
		}
		if sc.AllowPrivilegeEscalation == nil || *sc.AllowPrivilegeEscalation {
			add(RulePrivileged, field+".allowPrivilegeEscalation", "allowPrivilegeEscalation must be false")
		}
		if sc.ReadOnlyRootFilesystem == nil || !*sc.ReadOnlyRootFilesystem {
			add(RuleReadOnlyRoot, field+".readOnlyRootFilesystem", "the container root filesystem must be read-only")
		}
		nonRoot := sc.RunAsNonRoot != nil && *sc.RunAsNonRoot
		if !nonRoot && !podNonRoot {
			add(RuleNonRoot, field+".runAsNonRoot", "runAsNonRoot must be enabled on the pod or the container")
		}
		if sc.RunAsUser != nil && *sc.RunAsUser == 0 {
			add(RuleNonRoot, field+".runAsUser", "running as uid 0 is forbidden")
		}
		if sc.Capabilities == nil {
			add(RuleCapabilities, field+".capabilities", "capabilities must drop ALL")
		} else {
			if len(sc.Capabilities.Add) > 0 {
				add(RuleCapabilities, field+".capabilities.add", "adding capabilities is forbidden: %s", strings.Join(sc.Capabilities.Add, ","))
			}
			if !containsFold(sc.Capabilities.Drop, "ALL") {
				add(RuleCapabilities, field+".capabilities.drop", "capabilities must drop ALL")
			}
		}
		if !seccompOK(sc.SeccompProfile) && !seccompOK(podSeccomp(spec.SecurityContext)) {
			add(RuleSeccomp, field+".seccompProfile", "a RuntimeDefault or Localhost seccomp profile is required")
		}
		if sc.ProcMount != nil && strings.EqualFold(*sc.ProcMount, "unmasked") {
			add(RulePrivileged, field+".procMount", "procMount Unmasked is forbidden")
		}
		if hostProcess(sc.WindowsOptions) {
			add(RulePrivileged, field+".windowsOptions", "hostProcess containers are forbidden")
		}
		if len(container.VolumeDevices) > 0 {
			add(RulePrivileged, field+".volumeDevices", "raw block devices are forbidden")
		}
		for _, port := range container.Ports {
			if port.HostPort != 0 || port.HostIP != "" {
				add(RuleHostPort, field+".ports", "host ports are forbidden")
			}
		}
	}
	if spec.SecurityContext != nil && hostProcess(spec.SecurityContext.WindowsOptions) {
		add(RulePrivileged, "spec.securityContext.windowsOptions", "hostProcess containers are forbidden")
	}

	// --- scheduling: pool, tolerations, runtime class --------------------
	pool, gpuModel := requestedPool(spec.NodeSelector)
	ns := spec.NodeSelector
	if ns != nil {
		if role := ns[nodeRoleLabel]; role != nodeRoleCompute {
			add(RuleNodeSelector, "spec.nodeSelector."+nodeRoleLabel, "workspaces must select a compute node (lab.example/role=compute)")
		}
		for key := range ns {
			if key == "node-role.kubernetes.io/control-plane" || key == "node-role.kubernetes.io/master" {
				add(RuleNodeSelector, "spec.nodeSelector."+key, "workspaces may not select the control plane")
			}
		}
	}

	totals, resourceNames, err := w.Totals()
	switch {
	case errors.Is(err, errFractionalGPU):
		add(RuleFractionalGPU, "spec.containers[].resources", "%v", err)
	case err != nil:
		add(RuleResources, "spec.containers[].resources", "%v", err)
	}
	gpu := totals.GPUCount()

	if gpu > 0 {
		if gpuModel == "" {
			add(RuleNodeSelector, "spec.nodeSelector."+gpuModelLabel, "a GPU workspace must select an explicit GPU model")
		}
		if c.Strict && len(c.GPUModels) == 0 {
			// A trusted verdict must name the authorised model; an omitted list is
			// not "all models".
			add(RulePool, "spec.nodeSelector."+gpuModelLabel, "the backend did not authorise a GPU model for this workspace")
		}
		if c.GPUTypeID == "" && len(c.GPUModels) > 0 && !toSet(c.GPUModels)[gpuModel] {
			add(RulePool, "spec.nodeSelector."+gpuModelLabel, "GPU model %q is not authorised for this user", gpuModel)
		}
		if spec.RuntimeClassName == nil || (*spec.RuntimeClassName != nvidiaRuntime && *spec.RuntimeClassName != workspaceNvidiaRuntime) {
			add(RuleRuntimeClass, "spec.runtimeClassName", "GPU workspaces must use an approved NVIDIA runtime class")
		}
		if pool == PoolCPU {
			add(RulePool, "spec.nodeSelector."+nodeRoleLabel, "a CPU pool selection cannot request GPUs")
		}
	} else {
		if gpuModel != "" {
			add(RulePool, "spec.nodeSelector."+gpuModelLabel, "a CPU-only workspace may not pin a GPU model")
		}
		if spec.RuntimeClassName != nil && (*spec.RuntimeClassName == nvidiaRuntime || *spec.RuntimeClassName == workspaceNvidiaRuntime) {
			add(RuleRuntimeClass, "spec.runtimeClassName", "a CPU-only workspace may not request an NVIDIA runtime class")
		}
		if pool != "" && pool != PoolCPU {
			add(RulePool, "spec.nodeSelector", "a workspace without GPUs may not claim pool %q", pool)
		}
	}
	if len(c.Pools) > 0 && pool != "" && !toSet(c.Pools)[pool] {
		add(RulePool, "spec.nodeSelector", "pool %q is not authorised for this user", pool)
	}
	if gpu > 0 && c.Strict {
		// A trusted verdict must carry the full R15 binding: a logical type id,
		// a whole-card count, the visible memory and the exact node selector.
		switch {
		case c.GPUTypeID == "":
			add(RulePool, "gpu", "the backend did not authorise a GPU type id")
		case c.GPUCount <= 0:
			add(RulePool, "gpu", "the backend did not authorise a whole-card GPU count")
		case c.GPUVisibleMemoryBytes <= 0:
			add(RulePool, "gpu", "the backend did not authorise the GPU visible memory")
		case !c.GPUWholeCard:
			add(RuleFractionalGPU, "gpu", "GPUs are allocated as whole cards only")
		case c.GPUMixedCardNode:
			add(RulePool, "gpu", "a node mixing GPU types cannot be used for exact allocation")
		case len(c.GPUNodeSelector) == 0:
			add(RuleNodeSelector, "gpu", "the backend did not authorise a GPU node selector")
		case c.GPUCount != gpu:
			add(RulePool, "gpu", "requested GPUs %d do not match the authorised count %d", gpu, c.GPUCount)
		}
		for key, value := range c.GPUNodeSelector {
			if spec.NodeSelector[key] != value {
				add(RuleNodeSelector, "spec.nodeSelector."+key,
					"the pod must select the authorised GPU value %q for %q", value, key)
			}
		}
	}

	out = append(out, homeViolations(w, c)...)
	out = append(out, ssdViolations(w, c)...)

	for i, toleration := range spec.Tolerations {
		field := fmt.Sprintf("spec.tolerations[%d]", i)
		key := toleration.Key
		if isNativeDefaultToleration(toleration) {
			continue
		}
		switch {
		case key == controlPlaneTaint || key == masterTaint:
			add(RuleTolerations, field, "tolerating the control plane taint is forbidden")
		case strings.EqualFold(toleration.Operator, "Exists"):
			add(RuleTolerations, field, "wildcard tolerations are forbidden")
		case key != poolTaintKey:
			add(RuleTolerations, field, "toleration key %q is not allowed", key)
		case gpu == 0 && toleration.Value != "":
			add(RuleTolerations, field, "a CPU-only workspace may not tolerate a GPU pool taint")
		case pool != "" && toleration.Value != pool && toleration.Value != "":
			add(RuleTolerations, field, "toleration value %q does not match the requested pool %q", toleration.Value, pool)
		}
	}

	// --- resource shape --------------------------------------------------
	for _, name := range SortedResourceNames(resourceNames) {
		if !allowedResourceNames()[name] {
			add(RuleUnknownResources, "spec.containers[].resources", "extended resource %q is not allowed for workspaces", name)
		}
	}
	if totals.NonIntegerGPU {
		add(RuleFractionalGPU, "spec.containers[].resources", "GPUs are allocated as whole cards only")
	}
	if totals.RequestMilliCPU > totals.LimitMilliCPU && totals.LimitMilliCPU > 0 {
		add(RuleResources, "spec.containers[].resources", "CPU requests exceed limits")
	}
	if totals.RequestMemory > totals.LimitMemory && totals.LimitMemory > 0 {
		add(RuleResources, "spec.containers[].resources", "memory requests exceed limits")
	}
	if (c.Strict || c.MaxCPU > 0) && totals.RequestMilliCPU > c.MaxCPU {
		add(RulePodBudget, "spec.containers[].resources.requests.cpu", "pod CPU %dm exceeds the authorised %dm", totals.RequestMilliCPU, c.MaxCPU)
	}
	if (c.Strict || c.MaxMemory > 0) && totals.RequestMemory > c.MaxMemory {
		add(RulePodBudget, "spec.containers[].resources.requests.memory", "pod memory %d bytes exceeds the authorised %d bytes", totals.RequestMemory, c.MaxMemory)
	}
	// With a trusted backend decision a zero GPU ceiling is a real ceiling:
	// CPU-only accounts may not request a card at all.
	if (c.Strict || c.MaxGPU > 0) && gpu > c.MaxGPU {
		add(RulePodBudget, "spec.containers[].resources.limits."+gpuResource, "requesting %d GPUs exceeds the authorised %d", gpu, c.MaxGPU)
	}
	if len(spec.Containers) == 0 {
		add(RuleResources, "spec.containers", "a workspace pod needs at least one container")
	}

	// --- replica strategy ------------------------------------------------
	if w.Replicas != nil && *w.Replicas > 1 {
		add(RuleReplicaStrategy, "spec.replicas", "a workspace runs exactly one pod; replicas=%d would double-book the budget", *w.Replicas)
	}
	out = append(out, exchangeViolations(w, c)...)
	if w.Kind == "Deployment" {
		switch w.Strategy {
		case "", "Recreate":
		case "RollingUpdate":
			if w.MaxSurge == nil || *w.MaxSurge != "0" {
				add(RuleReplicaStrategy, "spec.strategy.rollingUpdate.maxSurge", "rolling updates must not surge, or two pods consume the budget at once")
			}
		default:
			add(RuleReplicaStrategy, "spec.strategy.type", "unsupported deployment strategy %q", w.Strategy)
		}
	}
	return out
}

func checkEphemeralVolume(out *[]Violation, field, name string, body map[string]any, classes map[string]bool, maxBytes int64, strict bool) {
	add := func(rule, f, format string, args ...any) {
		*out = append(*out, Violation{Rule: rule, Field: f, Message: fmt.Sprintf(format, args...)})
	}
	template, _ := body["volumeClaimTemplate"].(map[string]any)
	spec, _ := template["spec"].(map[string]any)
	if spec == nil {
		add(RuleVolumeType, field, "ephemeral volume %q has no volumeClaimTemplate", name)
		return
	}
	class, _ := spec["storageClassName"].(string)
	if len(classes) > 0 && !classes[class] {
		add(RuleStorageClass, field+".ephemeral.storageClassName", "storage class %q is not approved for scratch", class)
	}
	modes, _ := spec["accessModes"].([]any)
	for _, mode := range modes {
		if s, _ := mode.(string); s != "ReadWriteOnce" {
			add(RuleStorageClass, field+".ephemeral.accessModes", "scratch must use ReadWriteOnce, got %q", s)
		}
	}
	if requests, ok := spec["resources"].(map[string]any); ok {
		if values, ok := requests["requests"].(map[string]any); ok {
			if raw, ok := values["storage"].(string); ok {
				bytes, err := project.ParseMemoryBytes(raw)
				if err != nil {
					add(RuleStorageClass, field+".ephemeral.resources", "invalid storage request %q", raw)
				} else if (maxBytes > 0 || strict) && bytes > maxBytes {
					add(RulePodBudget, field+".ephemeral.resources", "scratch request %d exceeds the authorised %d bytes", bytes, maxBytes)
				}
			}
		}
	}
}

// isNativeDefaultToleration matches the two tolerations the API server's
// DefaultTolerationSeconds plugin adds to ordinary Pods. Anything broader
// (other keys, effects, unbounded or long durations, values) stays forbidden.
func isNativeDefaultToleration(t Toleration) bool {
	switch t.Key {
	case "node.kubernetes.io/not-ready", "node.kubernetes.io/unreachable":
	default:
		return false
	}
	if !strings.EqualFold(t.Operator, "Exists") || t.Effect != "NoExecute" || t.Value != "" {
		return false
	}
	if t.TolerationSeconds == nil {
		return false
	}
	seconds := *t.TolerationSeconds
	return seconds > 0 && seconds <= 300
}

func affinityViolations(affinity map[string]any) []Violation {
	if len(affinity) == 0 {
		return nil
	}
	var out []Violation
	nodeAffinity, _ := affinity["nodeAffinity"].(map[string]any)
	required, _ := nodeAffinity["requiredDuringSchedulingIgnoredDuringExecution"].(map[string]any)
	terms, _ := required["nodeSelectorTerms"].([]any)
	for i, term := range terms {
		termMap, _ := term.(map[string]any)
		fields, _ := termMap["matchFields"].([]any)
		for j, f := range fields {
			field, _ := f.(map[string]any)
			key, _ := field["key"].(string)
			if key == "metadata.name" {
				out = append(out, Violation{
					Rule:    RuleNodeName,
					Field:   fmt.Sprintf("spec.affinity.nodeAffinity.nodeSelectorTerms[%d].matchFields[%d]", i, j),
					Message: "node affinity on metadata.name bypasses the scheduler",
				})
			}
		}
		expressions, _ := termMap["matchExpressions"].([]any)
		for j, e := range expressions {
			expr, _ := e.(map[string]any)
			key, _ := expr["key"].(string)
			operator, _ := expr["operator"].(string)
			values, _ := expr["values"].([]any)
			field := fmt.Sprintf("spec.affinity.nodeAffinity.nodeSelectorTerms[%d].matchExpressions[%d]", i, j)
			if key == controlPlaneTaint || key == masterTaint {
				out = append(out, Violation{Rule: RuleNodeSelector, Field: field, Message: "node affinity may not select the control plane"})
			}
			if key == nodeRoleLabel {
				for _, value := range values {
					if s, _ := value.(string); s == nodeRoleManagement && (operator == "In" || operator == "Exists") {
						out = append(out, Violation{Rule: RuleNodeSelector, Field: field, Message: "node affinity may not select management nodes"})
					}
				}
			}
		}
	}
	preferred, _ := nodeAffinity["preferredDuringSchedulingIgnoredDuringExecution"].([]any)
	for i, term := range preferred {
		termMap, _ := term.(map[string]any)
		pref, _ := termMap["preference"].(map[string]any)
		fields, _ := pref["matchFields"].([]any)
		for _, f := range fields {
			field, _ := f.(map[string]any)
			if key, _ := field["key"].(string); key == "metadata.name" {
				out = append(out, Violation{
					Rule:    RuleNodeName,
					Field:   fmt.Sprintf("spec.affinity.nodeAffinity.preferredDuringSchedulingIgnoredDuringExecution[%d]", i),
					Message: "node affinity on metadata.name bypasses the scheduler",
				})
			}
		}
	}
	return out
}

func requestedPool(nodeSelector map[string]string) (pool, gpuModel string) {
	if nodeSelector == nil {
		return "", ""
	}
	return nodeSelector[poolTaintKey], nodeSelector[gpuModelLabel]
}

func volumeSource(volume map[string]any) (string, map[string]any, bool) {
	for key, value := range volume {
		if key == "name" {
			continue
		}
		body, ok := value.(map[string]any)
		if !ok {
			return key, nil, true
		}
		return key, body, true
	}
	return "", nil, false
}

func seccompOK(profile *Seccomp) bool {
	if profile == nil {
		return false
	}
	switch profile.Type {
	case "RuntimeDefault", "Localhost":
		return true
	}
	return false
}

func podSeccomp(sc *PodSecurityContext) *Seccomp {
	if sc == nil {
		return nil
	}
	return sc.SeccompProfile
}

func hostProcess(options map[string]any) bool {
	if options == nil {
		return false
	}
	v, _ := options["hostProcess"].(bool)
	return v
}

func containsFold(list []string, want string) bool {
	for _, item := range list {
		if strings.EqualFold(item, want) {
			return true
		}
	}
	return false
}

func toSet(list []string) map[string]bool {
	out := make(map[string]bool, len(list))
	for _, item := range list {
		out[item] = true
	}
	return out
}

// --- quantity helpers ----------------------------------------------------

func cpuMillis(quantity string) (int64, error) {
	if quantity == "" {
		return 0, nil
	}
	return project.ParseMilliCPU(quantity)
}

func memoryBytes(quantity string) (int64, error) {
	if quantity == "" {
		return 0, nil
	}
	return project.ParseMemoryBytes(quantity)
}

func parseWholeGPU(quantity string) (int, error) {
	if quantity == "" {
		return 0, nil
	}
	if strings.HasSuffix(quantity, "m") {
		return 0, fmt.Errorf("%q is not a whole GPU", quantity)
	}
	value, err := strconv.ParseFloat(quantity, 64)
	if err != nil {
		return 0, fmt.Errorf("invalid GPU quantity %q", quantity)
	}
	if value < 0 || value != math.Trunc(value) {
		return 0, fmt.Errorf("%q is not a whole GPU", quantity)
	}
	return int(value), nil
}

// SortedViolations orders violations deterministically for diffable output.
func SortedViolations(in []Violation) []Violation {
	out := append([]Violation(nil), in...)
	sort.SliceStable(out, func(i, j int) bool {
		if out[i].Rule != out[j].Rule {
			return out[i].Rule < out[j].Rule
		}
		return out[i].Field < out[j].Field
	})
	return out
}
