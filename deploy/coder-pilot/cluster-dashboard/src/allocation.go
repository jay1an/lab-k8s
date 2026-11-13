package labcluster

import (
	"context"
	"encoding/json"
	"fmt"
	"net/url"

	corev1 "k8s.io/api/core/v1"
	"k8s.io/apimachinery/pkg/api/resource"
	resourcehelper "k8s.io/component-helpers/resource"
)

const gpuResource corev1.ResourceName = "nvidia.com/gpu"

type Resources struct {
	CPUMillis    int64 `json:"cpuMillis"`
	RAMBytes     int64 `json:"ramBytes"`
	ScratchBytes int64 `json:"scratchBytes"`
	GPUs         int64 `json:"gpus"`
}

// Read only the fields used by the scheduler. Discard workload identities.
func (r *Reader) allocations(ctx context.Context) (map[string]Resources, error) {
	sums := make(map[string]corev1.ResourceList)
	query := url.Values{"limit": {"100"}, "fieldSelector": {"status.phase!=Succeeded,status.phase!=Failed"}}
	for page := 0; page < 20; page++ {
		body, err := r.read(ctx, "/api/v1/pods?"+query.Encode())
		if err != nil {
			return nil, err
		}
		var list corev1.PodList
		if err := json.Unmarshal(body, &list); err != nil || list.Items == nil {
			return nil, fmt.Errorf("invalid Kubernetes workload list")
		}
		for i := range list.Items {
			pod := &list.Items[i]
			node := pod.Spec.NodeName
			if node == "" || pod.Status.Phase == corev1.PodSucceeded || pod.Status.Phase == corev1.PodFailed {
				continue
			}
			requests := resourcehelper.PodRequests(pod, resourcehelper.PodResourcesOptions{
				UseStatusResources: true, InPlacePodLevelResourcesVerticalScalingEnabled: true,
				UseDRANodeAllocatableResourceClaimStatus: true,
			})
			if sums[node] == nil {
				sums[node] = corev1.ResourceList{}
			}
			for _, name := range []corev1.ResourceName{corev1.ResourceCPU, corev1.ResourceMemory, corev1.ResourceEphemeralStorage, gpuResource} {
				total := sums[node][name]
				total.Add(requests[name])
				sums[node][name] = total
			}
		}
		if list.Continue == "" {
			result := make(map[string]Resources, len(sums))
			for node, sum := range sums {
				cpu, ram := sum[corev1.ResourceCPU], sum[corev1.ResourceMemory]
				disk, gpu := sum[corev1.ResourceEphemeralStorage], sum[gpuResource]
				for _, value := range []resource.Quantity{cpu, ram, disk, gpu} {
					if value.Sign() < 0 || value.CmpInt64(9_007_199_254_740) > 0 {
						return nil, fmt.Errorf("invalid total resource quantity")
					}
				}
				result[node] = Resources{cpu.MilliValue(), ram.Value(), disk.Value(), gpu.Value()}
			}
			return result, nil
		}
		if list.Continue == query.Get("continue") {
			break
		}
		query.Set("continue", list.Continue)
	}
	return nil, fmt.Errorf("incomplete Kubernetes workload list")
}
