package controller

import (
	"context"
	"strconv"

	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

// isCompletedHomeInitPod recognizes the controller's own completed, identity-
// checked Home initialization Pod. It must not keep a never-created reservation
// alive forever, but an unknown Pod still must. The image and all identity/PVC
// labels are verified; a bare home-init label is not enough.
func (c *Controller) isCompletedHomeInitPod(ctx context.Context, pod map[string]any, user policy.User) bool {
	if c.HomeInitImage == "" {
		return false
	}
	meta := nestedMap(pod, "metadata")
	labels := nestedMap(meta, "labels")
	if labels["lab.example/home-init"] != "true" || labels["lab.example/owner-id"] != user.UserID ||
		labels["lab.example/home-claim"] != policy.HomeClaimFor(user.UserID) {
		return false
	}
	for _, key := range []string{
		"lab.example/pvc-uid", "lab.example/home-task-id", "lab.example/home-attempt",
		"lab.example/home-uid", "lab.example/home-gid",
	} {
		if value, _ := labels[key].(string); value == "" {
			return false
		}
	}
	attempt, err := strconv.Atoi(stringValue(labels["lab.example/home-attempt"]))
	if err != nil || attempt < 1 {
		return false
	}
	uid, _ := labels["lab.example/home-uid"].(string)
	gid, _ := labels["lab.example/home-gid"].(string)
	if user.Home.UID != nil && uid != strconv.FormatInt(*user.Home.UID, 10) {
		return false
	}
	if user.Home.GID != nil && gid != strconv.FormatInt(*user.Home.GID, 10) {
		return false
	}
	pvc, found, err := c.Client.GetObject(ctx, project.PVClaimResource, user.Namespace, user.Home.Claim)
	if err != nil || !found {
		return false
	}
	if stringValue(nestedMap(pvc, "metadata")["uid"]) != stringValue(labels["lab.example/pvc-uid"]) {
		return false
	}
	volumes, _ := nestedMap(pod, "spec")["volumes"].([]any)
	containers, _ := nestedMap(pod, "spec")["containers"].([]any)
	homeVolume := ""
	for _, raw := range volumes {
		v, _ := raw.(map[string]any)
		ref, _ := v["persistentVolumeClaim"].(map[string]any)
		if stringValue(ref["claimName"]) == user.Home.Claim {
			homeVolume = stringValue(v["name"])
		}
	}
	if homeVolume == "" || len(containers) != 1 {
		return false
	}
	container, _ := containers[0].(map[string]any)
	hasMount := false
	mounts, _ := container["volumeMounts"].([]any)
	for _, raw := range mounts {
		m, _ := raw.(map[string]any)
		if stringValue(m["mountPath"]) == "/home" && stringValue(m["name"]) == homeVolume {
			hasMount = true
		}
	}
	if !hasMount {
		return false
	}
	if status := stringValue(nestedMap(pod, "status")["phase"]); status != "Succeeded" {
		return false
	}
	containers, _ = nestedMap(pod, "spec")["containers"].([]any)
	if len(containers) == 0 {
		return false
	}
	for _, raw := range containers {
		container, _ := raw.(map[string]any)
		if stringValue(container["image"]) != c.HomeInitImage {
			return false
		}
	}
	statusContainers, _ := nestedMap(pod, "status")["containerStatuses"].([]any)
	if len(statusContainers) == 0 {
		return false
	}
	for _, raw := range statusContainers {
		cs, _ := raw.(map[string]any)
		state, _ := cs["state"].(map[string]any)
		terminated, _ := state["terminated"].(map[string]any)
		if terminated == nil || terminated["exitCode"] != float64(0) {
			return false
		}
	}
	return true
}
