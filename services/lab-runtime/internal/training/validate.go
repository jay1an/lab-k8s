package training

import (
	"fmt"
	"maps"
	"reflect"
	"slices"
	"strings"
)

func field(m obj, key string) obj { v, _ := m[key].(obj); return v }
func metadata(o obj) obj          { return field(o, "metadata") }
func str(o obj, k string) string  { v, _ := o[k].(string); return v }
func UID(o obj) string            { return str(metadata(o), "uid") }
func ID(o obj) string             { return str(field(metadata(o), "labels"), Label) }
func IsTask(o obj) bool {
	labels := field(metadata(o), "labels")
	return labels[Label] != nil || labels["app"] == App || labels[Phase] != nil
}
func suspended(job obj) bool { return field(job, "spec")["suspend"] == true }

func childLabels(labels obj, name, uid string) {
	for _, prefix := range []string{"", "batch.kubernetes.io/"} {
		labels[prefix+"controller-uid"] = uid
		labels[prefix+"job-name"] = name
	}
}

func defaults(spec obj, pod bool) {
	if spec["dnsPolicy"] == nil {
		spec["dnsPolicy"] = "ClusterFirst"
	}
	spec["schedulerName"] = "default-scheduler"
	c := spec["containers"].([]any)[0].(obj)
	c["terminationMessagePath"] = "/dev/termination-log"
	c["terminationMessagePolicy"] = "File"
	if !pod {
		return
	}
	spec["serviceAccountName"] = "default"
	spec["serviceAccount"] = "default"
	spec["priority"] = float64(-10)
	spec["preemptionPolicy"] = "Never"
	spec["tolerations"] = []any{
		obj{"key": "node.kubernetes.io/not-ready", "effect": "NoExecute", "operator": "Exists", "tolerationSeconds": float64(300)},
		obj{"key": "node.kubernetes.io/unreachable", "effect": "NoExecute", "operator": "Exists", "tolerationSeconds": float64(300)},
	}
}

// Report the changed field, never the command, code, log data or values.
func compare(a, b any, at string) error {
	if reflect.DeepEqual(a, b) {
		return nil
	}
	if x, ok := a.(obj); ok {
		if y, ok := b.(obj); ok {
			for _, k := range slices.Sorted(maps.Keys(x)) {
				if err := compare(x[k], y[k], at+"."+k); err != nil {
					return err
				}
			}
			for k := range y {
				if _, ok := x[k]; !ok {
					return fmt.Errorf("unexpected field at %s.%s", at, k)
				}
			}
		}
	}
	if x, ok := a.([]any); ok {
		if y, ok := b.([]any); ok && len(x) == len(y) {
			for i := range x {
				if err := compare(x[i], y[i], at+"[]"); err != nil {
					return err
				}
			}
		}
	}
	return fmt.Errorf("training contract mismatch at %s", at)
}

func MatchJob(p Plan, job obj) error {
	m := metadata(job)
	uid := UID(job)
	if job["kind"] != "Job" || job["apiVersion"] != "batch/v1" || m["name"] != Name(p) || m["namespace"] != Namespace(p) ||
		m["ownerReferences"] != nil || !ValidID(uid) || (p.JobUID != "" && p.JobUID != uid) {
		return fmt.Errorf("training Job identity mismatch")
	}
	want, err := Build(p, suspended(job))
	if err != nil {
		return err
	}
	if err := compare(metadata(want)["labels"], m["labels"], "job.labels"); err != nil {
		return err
	}
	spec := field(want, "spec")
	spec["manualSelector"] = false
	spec["selector"] = obj{"matchLabels": obj{"batch.kubernetes.io/controller-uid": uid}}
	template := field(spec, "template")
	childLabels(field(metadata(template), "labels"), Name(p), uid)
	defaults(field(template, "spec"), false)
	return compare(spec, job["spec"], "job.spec")
}

// A finalized workload can outlive its policy record. Check the immutable
// job/child relationship independently of any permission to run a new Pod.
func matchPodIdentity(p Plan, pod obj) error {
	m := metadata(pod)
	name := str(m, "name")
	if pod["kind"] != "Pod" || pod["apiVersion"] != "v1" || m["namespace"] != Namespace(p) ||
		p.JobUID == "" || !ValidID(UID(pod)) || (p.PodUID != "" && UID(pod) != p.PodUID) ||
		m["generateName"] != Name(p)+"-" || !strings.HasPrefix(name, Name(p)+"-") {
		return fmt.Errorf("training Pod identity mismatch")
	}
	refs, _ := m["ownerReferences"].([]any)
	if len(refs) != 1 {
		return fmt.Errorf("missing training parent")
	}
	ref, _ := refs[0].(obj)
	if ref["kind"] != "Job" || ref["apiVersion"] != "batch/v1" || ref["name"] != Name(p) || ref["uid"] != p.JobUID ||
		ref["controller"] != true || ref["blockOwnerDeletion"] != true {
		return fmt.Errorf("training parent identity mismatch")
	}
	return nil
}

// ManagedPod identifies a Job child for the sole purpose of Kubernetes
// finalizer removal. No scheduling decision may rely on this check.
func ManagedPod(pod obj, owner string) bool {
	labels := field(metadata(pod), "labels")
	p := Plan{ID: ID(pod), Owner: owner, Phase: str(labels, Phase), JobUID: str(labels, "batch.kubernetes.io/controller-uid")}
	if p.Phase == "train" && str(metadata(pod), "generateName") == Name(p)+"-peer-" {
		p.NodeRank = 1
	}
	if !ValidID(p.ID) || !ValidID(owner) || !ValidID(p.JobUID) || (p.Phase != "train" && p.Phase != "prepare") || matchPodIdentity(p, pod) != nil {
		return false
	}
	expected := taskLabels(p)
	childLabels(expected, Name(p), p.JobUID)
	return compare(expected, labels, "pod.labels") == nil
}

func MatchPod(p Plan, pod obj, allowScheduled bool) error {
	if err := matchPodIdentity(p, pod); err != nil {
		return err
	}
	m := metadata(pod)
	want, err := Build(p, false)
	if err != nil {
		return err
	}
	template := field(field(want, "spec"), "template")
	labels := field(metadata(template), "labels")
	childLabels(labels, Name(p), p.JobUID)
	if err := compare(labels, m["labels"], "pod.labels"); err != nil {
		return err
	}
	spec := field(template, "spec")
	defaults(spec, true)
	got := field(pod, "spec")
	if allowScheduled {
		if node := str(got, "nodeName"); node != "" {
			if place := memberPlacement(p); place != nil && place.Node != node {
				return fmt.Errorf("training node does not match placement")
			}
			spec["nodeName"] = node
		}
	}
	return compare(spec, got, "pod.spec")
}

// Typed Kubernetes LIST items omit TypeMeta. This must only be used by the
// caller of the corresponding typed resource endpoint, never by admission.
func FromList(raw obj, kind string) obj {
	x := maps.Clone(raw)
	if x["kind"] == nil && x["apiVersion"] == nil {
		switch kind {
		case "pods":
			x["kind"] = "Pod"
			x["apiVersion"] = "v1"
		case "jobs":
			x["kind"] = "Job"
			x["apiVersion"] = "batch/v1"
		}
	}
	return x
}
