package project

import (
	"lab.internal/training-hardware"
	"strconv"

	"lab.example.org/lab-runtime/internal/desired"
)

func quotaObject(user desired.User) Object {
	namespace := desired.Namespace(user.UserID)
	return Object{
		Resource: QuotaResource, Namespace: namespace, Name: "lab-runtime-budget",
		Body: map[string]any{
			"apiVersion": "v1", "kind": "ResourceQuota",
			"metadata": map[string]any{
				"name": "lab-runtime-budget", "namespace": namespace,
				"labels": map[string]any{PartOfLabel: PartOfValue, ManagedByLabel: ManagedByValue},
			},
			"spec": map[string]any{"hard": namespaceLimits(user)},
		},
	}
}

// namespaceLimits includes platform Pods. Policy still enforces the owner's
// unmodified compute entitlement, including per-pool GPU counts.
func namespaceLimits(user desired.User) map[string]any {
	// Omitted resources are unbounded. Always emit the primary dimensions,
	// including the suspended account's all-zero ceiling on new allocations.
	hard := map[string]any{
		"pods": "0", "persistentvolumeclaims": "0", "requests.storage": "0",
		"requests.cpu": "0", "limits.cpu": "0", "requests.memory": "0", "limits.memory": "0",
		"requests.nvidia.com/gpu": "0", "limits.nvidia.com/gpu": "0",
	}
	if user.Status == desired.StatusSuspended {
		return hard
	}
	q := user.Quota
	pods := q.Pods
	reqCPU, limCPU := q.CPUMillicores, q.CPUMillicores
	reqMemory, limMemory := q.MemoryBytes, q.MemoryBytes
	// A training run consumes the owner's CPU, RAM and GPU entitlement.
	pods += trainingPods(q)

	// Initialization and an optional attachment grace period are mutually
	// exclusive. Either must fit even if Policy grants zero workspace CPU.
	home := longhornHome(user.Home)
	if home {
		pods++
		reqCPU += minimumCPU
		limCPU += minimumCPU
		reqMemory += minimumMemory
		limMemory += minimumMemory
	}
	dav := user.Exchange != nil || user.ProjectViewID != ""
	if dav {
		// A single owner DAV process serves both views across all workspaces.
		pods++
		reqCPU += minimumCPU
		limCPU += davLimit(user.ProjectViewID != "" || user.Exchange.Phase == "ready")
		reqMemory += minimumMemory
		limMemory += davMemory
	}
	hard["pods"] = strconv.Itoa(pods)
	hard["requests.cpu"] = milliCPU(reqCPU)
	hard["limits.cpu"] = milliCPU(limCPU)
	hard["requests.memory"] = bytesQuantity(reqMemory)
	hard["limits.memory"] = bytesQuantity(limMemory)
	hard["requests.nvidia.com/gpu"] = strconv.Itoa(q.GPUTotal)
	hard["limits.nvidia.com/gpu"] = strconv.Itoa(q.GPUTotal)
	claims, storage := claimBudget(user)
	hard["persistentvolumeclaims"] = strconv.Itoa(claims)
	hard["requests.storage"] = bytesQuantity(storage)
	grace := home && q.HomeGrace && user.Home.Initialized && user.Home.Ready
	includeScratch(hard, q, dav, grace)
	return hard
}

// Extra Pod slots cover only the two halves of one training. CPU, memory
// and accelerators are still capped by the aggregate owner entitlement.
func trainingPods(q desired.Quota) int {
	if !q.Training {
		return 0
	}
	for _, p := range hardware.Profiles() {
		capacity := q.GPUStandard
		if p.GPUTier == "premium" {
			capacity = q.GPUPremium
		}
		for _, group := range p.Pairs() {
			if group.Cards() <= capacity {
				return 2
			}
		}
	}
	return 1
}

func claimBudget(user desired.User) (int, int64) {
	claims, storage := 0, user.Quota.HomeStorageBytes
	if storage > 0 {
		claims++
	}
	if user.SSD != nil && user.SSD.CapacityBytes > 0 {
		claims++
		storage += user.SSD.CapacityBytes
	}
	if user.Exchange != nil {
		claims++
		storage += user.Exchange.CapacityBytes
	}
	// Public volumes charge each distinct 1 GiB claim once. The NAS data is
	// not part of the student's personal volume quota.
	seen := map[string]bool{}
	for _, claim := range user.PublicVolumeClaims {
		if (claim == "models" || claim == "datasets") && !seen[claim] {
			seen[claim] = true
			claims++
			storage += 1 << 30
		}
	}
	return claims, storage
}

// When the first DAV Pod is enabled, leave room for the workspace's own
// ephemeral request and limit as well as an independent training run.
func includeScratch(hard map[string]any, q desired.Quota, dav, grace bool) {
	const request, limit = 128 << 20, 1 << 30
	req, lim := q.ScratchBytes, q.ScratchBytes
	if dav {
		req = max(req, request) + davScratchRequest
		lim = max(lim, limit) + davScratchLimit
	}
	if q.Training {
		req += request * int64(trainingPods(q))
		lim += limit * int64(trainingPods(q))
	}
	if grace {
		req += graceScratch
		lim += graceScratch
	}
	// Preserve a missing scratch ceiling on existing workspace-only accounts.
	if dav || q.Training || q.ScratchBytes > 0 {
		hard["requests.ephemeral-storage"] = bytesQuantity(req)
	}
	if dav {
		hard["limits.ephemeral-storage"] = bytesQuantity(lim)
	}
}

func limitRangeObject(user desired.User) Object {
	namespace := desired.Namespace(user.UserID)
	return Object{
		Resource:  LimitRangeResource,
		Namespace: namespace,
		Name:      "lab-runtime-limits",
		Body: map[string]any{
			"apiVersion": "v1",
			"kind":       "LimitRange",
			"metadata": map[string]any{
				"name":      "lab-runtime-limits",
				"namespace": namespace,
				"labels":    map[string]any{PartOfLabel: PartOfValue, ManagedByLabel: ManagedByValue},
			},
			"spec": map[string]any{
				"limits": []any{map[string]any{
					"type": "Container",
					"max": map[string]any{
						"cpu":    "32",
						"memory": "128Gi",
					},
					"min": ContainerMinimum(),
					"defaultRequest": map[string]any{
						"cpu":    "500m",
						"memory": "1Gi",
					},
					"default": map[string]any{
						"cpu":    "1",
						"memory": "2Gi",
					},
				}},
			},
		},
	}
}

func milliCPU(v int64) string {
	if v == 0 {
		// An explicit "0" reads better than "0m" in a quota that is meant to
		// block the resource entirely.
		return "0"
	}
	return strconv.FormatInt(v, 10) + "m"
}

func bytesQuantity(v int64) string { return strconv.FormatInt(v, 10) }
