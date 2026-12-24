package admission

import (
	"regexp"

	"lab.example.org/lab-runtime/internal/project"
)

var davHistoryName = regexp.MustCompile("^exchange-dav-([a-f0-9]{32})-([a-z0-9]{5,12})$")

// For an orphan-propagation deletion the garbage collector removes "orphan"
// after it has finished checking dependents. Only a terminating, scaled-down
// DAV history record can use this path. reviewGCUpdate additionally compares
// both objects in full and accepts only the removal of the single finalizer.
func idleDAVHistory(req *admissionRequest, old map[string]any) bool {
	if !isGCUpdateTarget(req) || req.Kind.Kind != "ReplicaSet" ||
		req.Resource.Group != "apps" || req.Resource.Version != "v1" ||
		req.Resource.Resource != "replicasets" || req.SubResource != "" ||
		old["kind"] != "ReplicaSet" || old["apiVersion"] != "apps/v1" {
		return false
	}
	meta, spec, status := mapOf(old, "metadata"), mapOf(old, "spec"), mapOf(old, "status")
	match := davHistoryName.FindStringSubmatch(req.Name)
	if match == nil || meta["name"] != req.Name || req.Namespace == "" || meta["namespace"] != req.Namespace ||
		str(meta["uid"]) == "" || meta["deletionTimestamp"] == nil ||
		spec["replicas"] != float64(0) || status["replicas"] != float64(0) ||
		meta["generation"] == nil || status["observedGeneration"] != meta["generation"] {
		return false
	}
	for _, key := range []string{"readyReplicas", "availableReplicas", "terminatingReplicas"} {
		if n := status[key]; n != nil && n != float64(0) {
			return false
		}
	}
	refs, _ := meta["ownerReferences"].([]any)
	if len(refs) != 1 {
		return false
	}
	ref, _ := refs[0].(map[string]any)
	if ref["kind"] != "Deployment" || ref["apiVersion"] != "apps/v1" || ref["controller"] != true ||
		str(ref["uid"]) == "" || ref["name"] != "exchange-dav-"+match[1] {
		return false
	}
	for _, obj := range []map[string]any{meta, mapOf(mapOf(spec, "template"), "metadata")} {
		labels := mapOf(obj, "labels")
		if labels[project.DAVAppLabel] != project.DAVAppValue ||
			labels[project.StorageIDLabel] != match[1] || labels["pod-template-hash"] != match[2] {
			return false
		}
	}
	return true
}
