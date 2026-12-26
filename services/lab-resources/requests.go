package main

import (
	"fmt"

	"lab.internal/resource-accounting"
)

func effectiveRequests(item pod) (accounting.Values, bool) {
	total, err := item.Spec.Effective(item.Status.ResizeStatus)
	return total.Requests, err == nil
}

// Resource totals and GPU attribution must describe the same complete pod
// list. Drop both on any unreadable row rather than reporting partial capacity.
func podAllocations(pods []pod) (map[string]accounting.Values, map[string][]GPUAllocation, error) {
	totals := map[string]accounting.Values{}
	gpuPods := map[string][]GPUAllocation{}
	for _, item := range pods {
		node := item.Spec.NodeName
		if node == "" || item.Status.Phase == "Succeeded" || item.Status.Phase == "Failed" {
			continue
		}
		requests, ok := effectiveRequests(item)
		if !ok {
			return nil, nil, fmt.Errorf("invalid request for a pod on %s", node)
		}
		next, err := totals[node].Add(requests)
		if err != nil {
			return nil, nil, err
		}
		totals[node] = next
		if requests.GPU > 0 {
			if allocation, ok := allocationFor(item, requests.GPU); ok {
				gpuPods[node] = append(gpuPods[node], allocation)
			}
		}
	}
	return totals, gpuPods, nil
}

func allocationFor(item pod, cards int64) (GPUAllocation, bool) {
	labels := item.Metadata.Labels
	if labels["lab.example/managed-by"] != "lab-runtime" || item.Metadata.UID == "" {
		return GPUAllocation{}, false
	}
	row := GPUAllocation{Node: item.Spec.NodeName, PodUID: item.Metadata.UID, Namespace: item.Metadata.Namespace, GPUCards: cards}
	row.WorkspaceID = labels["lab.example/workspace-id"]
	if row.WorkspaceID == "" {
		row.TrainingID = labels["lab.example/training-id"]
		return row, labels["app"] == "lab-training" && labels["lab.example/training-phase"] == "train" && row.TrainingID != ""
	}
	row.BuildID = labels["lab.example/build-id"]
	row.ReservationID = labels["lab.example/reservation-id"]
	row.SpecRevision = labels["lab.example/spec-revision"]
	return row, row.BuildID != "" && row.ReservationID != "" && row.SpecRevision != ""
}
