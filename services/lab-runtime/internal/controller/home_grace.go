package controller

import (
	"context"
	"slices"
	"time"

	"lab.example.org/lab-runtime/internal/homegrace"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
	"lab.example.org/lab-runtime/internal/training"
)

// Optional latency optimization. Run after accounting, use only complete
// lists, and bound the total API time. A miss falls back to normal CSI startup.
func (c *Controller) syncHomeGrace(ctx context.Context, users map[string]policy.User, byNS map[string][]map[string]any, plans map[string]policy.TrainingPlan) {
	if len(byNS) == 0 {
		return
	}
	ctx, cancel := context.WithTimeout(ctx, 1500*time.Millisecond)
	defer cancel()
	for ns, pods := range byNS {
		if ctx.Err() != nil {
			return
		}
		u := users[ns]
		if err := c.ensureHomeGrace(ctx, u, pods, plans); err != nil {
			c.logger().Warn("home grace deferred", "namespace", ns)
		}
	}
}

func (c *Controller) ensureHomeGrace(ctx context.Context, u policy.User, pods []map[string]any, plans map[string]policy.TrainingPlan) error {
	enabled := slices.Contains(c.HomeGraceOwners, u.UserID) && homegrace.Eligible(u)
	var candidate homegrace.Binding
	for _, pod := range pods {
		m := nestedMap(pod, "metadata")
		if m["name"] == homegrace.Name {
			binding, valid := homegrace.Match(pod, u.UserID, true)
			if !valid || m["deletionTimestamp"] != nil {
				return nil
			}
			status := nestedMap(pod, "status")
			expired := status["phase"] == "Failed" || status["phase"] == "Succeeded"
			// Completed Pods can be retained for job history. Do not let that
			// retention prolong the disk connection beyond the training run.
			if binding.TaskID() != "" && !slices.ContainsFunc(pods, func(p map[string]any) bool {
				owner := nestedMap(p, "metadata")
				return owner["name"] == binding.Parent && owner["uid"] == binding.UID && owner["deletionTimestamp"] == nil &&
					nestedMap(p, "status")["phase"] == "Running"
			}) {
				expired = true
			}
			if !enabled || expired || u.Home.Volume != "pvc-"+binding.PVCUID ||
				(binding.TaskID() != "" && !(c.ManagedStudents && c.managesUser(u) && u.ManagedTraining) && !slices.Contains(c.TrainingOwners, u.UserID)) {
				return c.Client.DeleteDependentPod(ctx, u.Namespace, homegrace.Name, stringOf(m["uid"]))
			}
			// A non-blocking owner reference handles ordinary workspace stops
			// even when Runtime has been restarted or is unavailable.
			return nil
		}
		if !enabled {
			continue
		}
		b, ok := homegrace.Candidate(u, pod)
		if plan, known := plans[training.ID(pod)]; !ok && known && (c.ManagedStudents && c.managesUser(u) && u.ManagedTraining || slices.Contains(c.TrainingOwners, u.UserID)) {
			b, ok = homegrace.TaskCandidate(u, pod, plan)
		}
		if ok && (candidate.UID == "" || b.UID < candidate.UID) {
			candidate = b
		}
	}
	if candidate.UID == "" {
		return nil
	}
	stale, _, err := c.staleRevision(ctx, u.Namespace, u.Revision)
	if err != nil || stale {
		return err
	}
	if err := candidate.Check(ctx, c.Client, c.Policy); err != nil {
		return err
	}
	_, err = c.Client.CreateObject(ctx, project.PodResource, u.Namespace, candidate.Pod())
	return err
}
