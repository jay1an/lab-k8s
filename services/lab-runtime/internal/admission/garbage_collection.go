package admission

import (
	"encoding/json"
	"reflect"

	"lab.example.org/lab-runtime/internal/decision"
)

const gcUsername = "system:serviceaccount:kube-system:generic-garbage-collector"

func isGCUpdateTarget(req *admissionRequest) bool {
	if req.Operation != "UPDATE" || req.UserInfo.Username != gcUsername ||
		req.Kind.Group != "apps" || req.Kind.Version != "v1" {
		return false
	}
	return req.Kind.Kind == "Deployment" || req.Kind.Kind == "ReplicaSet"
}

// Only the GC may finish a deletion. Normal foreground deletion and
// idle DAV history both require the same full-object equality below.
func (h *Handler) reviewGCUpdate(req *admissionRequest, resp *admissionResponse) *admissionResponse {
	if len(req.OldObject) == 0 {
		return h.deny(resp, decision.CodeSecurityRule, "garbage collection update has no old object")
	}
	var oldObj, newObj map[string]any
	if err := json.Unmarshal(req.OldObject, &oldObj); err != nil {
		return h.deny(resp, decision.CodeSecurityRule, "old object is not valid JSON")
	}
	if len(req.Object) == 0 {
		return h.deny(resp, decision.CodeSecurityRule, "garbage collection update has no object")
	}
	if err := json.Unmarshal(req.Object, &newObj); err != nil {
		return h.deny(resp, decision.CodeSecurityRule, "object is not valid JSON")
	}
	oldMeta, _ := oldObj["metadata"].(map[string]any)
	newMeta, _ := newObj["metadata"].(map[string]any)
	if oldMeta == nil || newMeta == nil {
		return h.deny(resp, decision.CodeSecurityRule, "garbage collection object has no metadata")
	}
	if oldMeta["deletionTimestamp"] == nil || newMeta["deletionTimestamp"] == nil ||
		!reflect.DeepEqual(oldMeta["deletionTimestamp"], newMeta["deletionTimestamp"]) {
		return h.deny(resp, decision.CodeSecurityRule, "garbage collection update requires a deleting object")
	}
	if !reflect.DeepEqual(oldMeta["uid"], newMeta["uid"]) ||
		!reflect.DeepEqual(oldMeta["name"], newMeta["name"]) ||
		!reflect.DeepEqual(oldMeta["namespace"], newMeta["namespace"]) {
		return h.deny(resp, decision.CodeSecurityRule, "garbage collection update changed object identity")
	}
	oldFinalizers, okOld := oldMeta["finalizers"].([]any)
	newFinalizers, okNew := newMeta["finalizers"].([]any)
	if !okOld {
		return h.deny(resp, decision.CodeSecurityRule, "garbage collection update has no old finalizer array")
	}
	// The API may serialize an emptied finalizer list as [] or null.
	if !okNew {
		if newMeta["finalizers"] == nil {
			newFinalizers, okNew = []any{}, true
		} else {
			return h.deny(resp, decision.CodeSecurityRule, "garbage collection update has an invalid new finalizer array")
		}
	}
	target, audit := "foregroundDeletion", "lab.example/gc-foreground-deletion"
	if len(oldFinalizers) == 1 && oldFinalizers[0] == "orphan" && idleDAVHistory(req, oldObj) {
		target, audit = "orphan", "lab.example/gc-dav-history"
	}
	oldRest := make([]any, 0, len(oldFinalizers))
	removed := 0
	for _, f := range oldFinalizers {
		if f == target && removed == 0 {
			removed++
			continue
		}
		oldRest = append(oldRest, f)
	}
	if removed != 1 || !reflect.DeepEqual(oldRest, newFinalizers) {
		return h.deny(resp, decision.CodeSecurityRule, "garbage collection update must remove exactly one "+target+" finalizer")
	}
	// Ignore only transport metadata. Spec, status, ownerReferences, labels,
	// annotations, generation, protected fields and all other metadata remain
	// byte-for-byte equivalent in the normalized objects.
	oldNorm := cloneMap(oldObj)
	newNorm := cloneMap(newObj)
	for _, m := range []map[string]any{oldNorm["metadata"].(map[string]any), newNorm["metadata"].(map[string]any)} {
		delete(m, "finalizers")
		delete(m, "resourceVersion")
		delete(m, "managedFields")
	}
	if !reflect.DeepEqual(oldNorm, newNorm) {
		return h.deny(resp, decision.CodeSecurityRule, "garbage collection update changed protected object data")
	}
	resp.AuditAnnotations = map[string]string{audit: "allowed"}
	h.mu.Lock()
	h.allowed++
	h.mu.Unlock()
	return resp
}

func cloneMap(in map[string]any) map[string]any {
	raw, _ := json.Marshal(in)
	var out map[string]any
	_ = json.Unmarshal(raw, &out)
	return out
}
