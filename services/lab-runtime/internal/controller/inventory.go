package controller

import (
	"context"
	"fmt"
	"slices"

	"lab.example.org/lab-runtime/internal/homegrace"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
	"lab.example.org/lab-runtime/internal/training"
)

// A Pod may already be gone while a controller can still replace it. Keep
// those two kinds of evidence separate until the release decision.
type workloadInventory struct {
	pods          []map[string]any
	hasPod        map[string]bool
	canCreatePod  map[string]bool
	unknown       map[string]int
	gracePods     map[string][]map[string]any
	trainingPlans map[string]policy.TrainingPlan
}

type unattributedObject struct {
	kind      string
	namespace string
	object    map[string]any
}

func (c *Controller) listWorkloads(ctx context.Context, namespaces map[string]policy.User) (*workloadInventory, error) {
	list := func(resource kube.Resource, label string) ([]map[string]any, error) {
		objects, err := c.Client.ListObjects(ctx, resource, "", "")
		// Without a namespace we cannot prove which reservation this
		// item belongs to. Reject the inventory instead of dropping it.
		for _, object := range objects {
			if stringValue(nestedMap(object, "metadata")["namespace"]) == "" {
				err = fmt.Errorf("missing workload namespace")
				break
			}
		}
		if err != nil {
			c.mu.Lock()
			c.stats.ListFailures++
			c.mu.Unlock()
			return nil, fmt.Errorf("list %s: %w", label, err)
		}
		return objects, nil
	}
	pods, err := list(project.PodResource, "pods")
	if err != nil {
		return nil, err
	}
	inventory := &workloadInventory{
		pods:         pods,
		hasPod:       map[string]bool{},
		canCreatePod: map[string]bool{},
		gracePods:    map[string][]map[string]any{},
		unknown:      map[string]int{},
	}

	// Every supported producer must be listed successfully. A non-workspace
	// Deployment/ReplicaSet may be the personal DAV service. Keep both lists
	// for the independent ownership check before excluding anything.
	producers := []struct {
		resource kube.Resource
		label    string
	}{
		{project.DeploymentResource, "deployments"},
		{project.ReplicaSetResource, "replicasets"},
		{project.StatefulSetResource, "statefulsets"},
		{project.DaemonSetResource, "daemonsets"},
		{project.JobResource, "jobs"},
		{project.CronJobResource, "cronjobs"},
	}
	var unattributed []unattributedObject
	var deployments, replicasets []map[string]any
	for _, kind := range producers {
		objects, err := list(kind.resource, kind.label)
		if err != nil {
			return nil, err
		}
		for _, object := range objects {
			ns, _ := nestedMap(object, "metadata")["namespace"].(string)
			if _, ok := namespaces[ns]; !ok {
				continue
			}
			switch kind.label {
			case "deployments":
				deployments = append(deployments, object)
			case "replicasets":
				replicasets = append(replicasets, object)
			}
			if wsID := objectWorkspaceID(object); wsID != "" {
				inventory.canCreatePod[wsID] = true
			} else {
				unattributed = append(unattributed, unattributedObject{kind.label, ns, object})
			}
		}
	}
	for _, pod := range pods {
		meta := nestedMap(pod, "metadata")
		ns, _ := meta["namespace"].(string)
		user, managed := namespaces[ns]
		if managed && c.collectGracePod(inventory, user, pod) {
			continue
		}
		wsID, _ := nestedMap(meta, "labels")[project.WorkspaceIDLabel].(string)
		if wsID != "" {
			inventory.hasPod[wsID] = true
		} else if managed && !c.isCompletedHomeInitPod(ctx, pod, user) {
			unattributed = append(unattributed, unattributedObject{"pods", ns, pod})
		}
	}
	trustedDAV := c.trustedDAVObjects(namespaces, deployments, replicasets, pods)
	inventory.trainingPlans = c.countUnattributed(ctx, inventory.unknown, namespaces, unattributed, trustedDAV)
	return inventory, nil
}

// Keep candidates for Home grace maintenance. Exclude only a complete,
// non-mounting management Pod matching the current student's volume.
func (c *Controller) collectGracePod(inventory *workloadInventory, user policy.User, pod map[string]any) bool {
	name, _ := nestedMap(pod, "metadata")["name"].(string)
	if name != homegrace.Name && !slices.Contains(c.HomeGraceOwners, user.UserID) {
		return false
	}
	ns := user.Namespace
	inventory.gracePods[ns] = append(inventory.gracePods[ns], pod)
	if name != homegrace.Name {
		return false
	}
	binding, valid := homegrace.Match(pod, user.UserID, true)
	return valid && user.Home.Volume == "pvc-"+binding.PVCUID
}

// Resolve non-workspace objects in two passes. A training Pod must match a
// previously verified Job. A name, label or missing response cannot suffice.
func (c *Controller) countUnattributed(ctx context.Context, unattributedByNS map[string]int, namespaces map[string]policy.User,
	unattributed []unattributedObject, trustedDAV map[string]bool) map[string]policy.TrainingPlan {
	plans := map[string]policy.TrainingPlan{}
	trustedJobs := map[string]bool{}
	for _, item := range unattributed {
		if item.kind != "jobs" || c.Policy == nil {
			continue
		}
		owner := namespaces[item.namespace].UserID
		id := training.ID(item.object)
		u := namespaces[item.namespace]
		dynamic := c.ManagedStudents && c.managesUser(u) && u.ManagedTraining
		if (!dynamic && !slices.Contains(c.TrainingOwners, owner)) || !training.ValidID(id) {
			continue
		}
		plan, err := c.Policy.TrainingPlan(ctx, id)
		member := training.ForObject(plan, item.object)
		if err != nil || plan.ID != id || plan.Owner != owner || member.JobUID == "" ||
			training.MatchJob(member, training.FromList(item.object, "jobs")) != nil {
			continue
		}
		plans[id] = plan
		trustedJobs[davObjectKey("jobs", item.namespace, item.object)] = true
	}
	for _, item := range unattributed {
		key := davObjectKey(item.kind, item.namespace, item.object)
		if trustedJobs[key] || trustedDAV[key] {
			continue
		}
		if item.kind == "pods" {
			p, ok := plans[training.ID(item.object)]
			p = training.ForObject(p, item.object)
			if ok && p.PodUID != "" && training.MatchPod(p, training.FromList(item.object, "pods"), true) == nil {
				continue
			}
		}
		unattributedByNS[item.namespace]++
	}
	for namespace, count := range unattributedByNS {
		if count > 0 {
			// One bounded line per managed namespace and scan: no object names,
			// no environment values, no user paths.
			c.logger().Info("unattributable objects keep the namespace non-empty",
				"namespace", namespace, "objects", count)
		}
	}

	return plans
}
