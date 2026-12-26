// Package homegrace keeps the existing CSI connection alive for a short
// restart. The Pod refers to the owner's PVC but no container can mount it.
// One workspace or training Pod owns it without waiting for its deletion.
package homegrace

import (
	"context"
	"fmt"
	"reflect"
	"regexp"
	"strconv"
	"strings"
	"time"

	"lab.example.org/lab-runtime/internal/id"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
	"lab.example.org/lab-runtime/internal/training"
	"lab.internal/training-hardware"
)

const (
	Name     = "lab-home-grace"
	Label    = "lab.example/home-grace"
	pvcLabel = "lab.example/pvc-uid"
	Image    = "lab.local/cpu-dev@sha256:2bfaec204cfe83e0b8bf8bdb451a0ebbb8660c93221189bc4535d3959421db76"
	Seconds  = 25
)

type object = map[string]any

func obj(m object, k string) object { v, _ := m[k].(object); return v }
func str(m object, k string) string { v, _ := m[k].(string); return v }
func list(m object, k string) []any { v, _ := m[k].([]any); return v }

type Binding struct {
	Owner, PVCUID, Parent, UID, Node string
}

var workspaceName = regexp.MustCompile(`^coder-([0-9a-f-]{36})-[a-z0-9]{1,10}-[a-z0-9]{5}$`)
var trainingName = regexp.MustCompile(`^lab-train-([0-9a-f-]{36})-[a-z0-9]{5}$`)

func (b Binding) TaskID() string {
	if task := trainingName.FindStringSubmatch(b.Parent); task != nil && id.Valid(task[1]) {
		return task[1]
	}
	return ""
}

func (b Binding) valid() bool {
	m := workspaceName.FindStringSubmatch(b.Parent)
	return id.Valid(b.Owner) && id.Valid(b.PVCUID) && id.Valid(b.UID) && (m != nil && id.Valid(m[1]) || b.TaskID() != "") &&
		hardware.ComputeNode(b.Node)
}

func Eligible(user policy.User) bool {
	h := user.Home
	return user.Status == "active" && id.Valid(user.UserID) && user.Namespace == policy.NamespaceFor(user.UserID) &&
		h.Ready && h.Initialized && h.BackendKind == "longhorn" && h.CSIDriver == "driver.longhorn.io" &&
		h.StorageClass == "lab-home-longhorn" && h.Claim == policy.HomeClaimFor(user.UserID) &&
		strings.HasPrefix(h.Volume, "pvc-") && id.Valid(strings.TrimPrefix(h.Volume, "pvc-"))
}

// A real, scheduled workspace must still use this claim. Admission repeats
// this check using fresh Pod and PVC reads before allowing creation.
func (b Binding) hasParent(p object) bool {
	meta, spec, status := obj(p, "metadata"), obj(p, "spec"), obj(p, "status")
	labels := obj(meta, "labels")
	if !b.valid() || b.TaskID() != "" || meta["namespace"] != policy.NamespaceFor(b.Owner) || meta["name"] != b.Parent ||
		meta["uid"] != b.UID || meta["deletionTimestamp"] != nil || status["phase"] != "Running" ||
		spec["nodeName"] != b.Node || obj(spec, "nodeSelector")["lab.example/role"] != "compute" ||
		labels["app"] != "coder-workspace" || labels[project.ManagedByLabel] != project.ManagedByValue ||
		labels[project.OwnerIDLabel] != b.Owner || labels["lab.example/coder-owner"] != b.Owner ||
		labels[project.WorkspaceIDLabel] != workspaceName.FindStringSubmatch(b.Parent)[1] ||
		!id.Valid(str(labels, "lab.example/build-id")) || !id.Valid(str(labels, "lab.example/reservation-id")) {
		return false
	}
	revision, err := strconv.ParseInt(str(labels, "lab.example/spec-revision"), 10, 64)
	if err != nil || revision < 1 {
		return false
	}
	ready := false
	for _, c := range list(status, "conditions") {
		condition, _ := c.(object)
		if condition["type"] == "Ready" && condition["status"] == "True" {
			ready = true
		}
	}
	for _, v := range list(spec, "volumes") {
		volume, _ := v.(object)
		if volume["name"] == "home" {
			return ready && obj(volume, "persistentVolumeClaim")["claimName"] == policy.HomeClaimFor(b.Owner)
		}
	}
	return false
}

// Match the approved build generation, never a stale Pod name.
func Candidate(user policy.User, p object) (Binding, bool) {
	m := obj(p, "metadata")
	b := Binding{user.UserID, strings.TrimPrefix(user.Home.Volume, "pvc-"), str(m, "name"), str(m, "uid"), str(obj(p, "spec"), "nodeName")}
	if !Eligible(user) || !b.hasParent(p) {
		return Binding{}, false
	}
	labels := obj(m, "labels")
	for _, w := range user.Workspaces {
		if w.ID == labels[project.WorkspaceIDLabel] && w.BuildID == labels["lab.example/build-id"] &&
			w.ReservationID == labels["lab.example/reservation-id"] && strconv.FormatInt(w.SpecRevision, 10) == labels["lab.example/spec-revision"] {
			return b, true
		}
	}
	return Binding{}, false
}

// Only the live training phase can hold a handoff. Require the same complete
// Job/Pod contract that protects training accounting, including both UIDs.
func (b Binding) hasTask(p object, plan policy.TrainingPlan) bool {
	meta, status := obj(p, "metadata"), obj(p, "status")
	if !b.valid() || plan.Phase != "train" || plan.Status != "running" || !plan.Deadline.After(time.Now()) || b.TaskID() != plan.ID ||
		plan.Owner != b.Owner || plan.Volume != "pvc-"+b.PVCUID || plan.PodUID != b.UID ||
		meta["name"] != b.Parent || meta["deletionTimestamp"] != nil || obj(p, "spec")["nodeName"] != b.Node ||
		status["phase"] != "Running" || training.MatchPod(plan, training.FromList(p, "pods"), true) != nil {
		return false
	}
	for _, item := range list(status, "conditions") {
		c, _ := item.(object)
		if c["type"] == "Ready" && c["status"] == "True" {
			return true
		}
	}
	return false
}

func TaskCandidate(u policy.User, p object, plan policy.TrainingPlan) (Binding, bool) {
	if !Eligible(u) || plan.Owner != u.UserID || plan.Volume != u.Home.Volume {
		return Binding{}, false
	}
	meta := obj(p, "metadata")
	b := Binding{u.UserID, strings.TrimPrefix(u.Home.Volume, "pvc-"), str(meta, "name"), str(meta, "uid"), str(obj(p, "spec"), "nodeName")}
	if !b.hasTask(p, plan) {
		return Binding{}, false
	}
	return b, true
}

func (b Binding) Check(ctx context.Context, client *kube.Client, plans *policy.Client) error {
	if client == nil || !b.valid() {
		return fmt.Errorf("invalid home grace binding")
	}
	ns, claim := policy.NamespaceFor(b.Owner), policy.HomeClaimFor(b.Owner)
	pvc, found, err := client.GetObject(ctx, project.PVClaimResource, ns, claim)
	if err != nil || !found {
		return fmt.Errorf("cannot confirm home grace claim")
	}
	m, spec := obj(pvc, "metadata"), obj(pvc, "spec")
	labels := obj(m, "labels")
	if m["deletionTimestamp"] != nil || m["namespace"] != ns || m["name"] != claim || m["uid"] != b.PVCUID ||
		labels[project.OwnerIDLabel] != b.Owner || labels[project.ManagedByLabel] != project.ManagedByValue ||
		labels["lab.example/home-backend"] != "longhorn" || spec["storageClassName"] != "lab-home-longhorn" ||
		spec["volumeName"] != "pvc-"+b.PVCUID || !reflect.DeepEqual(spec["accessModes"], []any{"ReadWriteMany"}) ||
		obj(pvc, "status")["phase"] != "Bound" {
		return fmt.Errorf("home grace claim changed")
	}
	p, found, err := client.GetObject(ctx, project.PodResource, ns, b.Parent)
	if err != nil || !found {
		return fmt.Errorf("home grace parent missing")
	}
	if task := b.TaskID(); task != "" {
		if plans == nil {
			return fmt.Errorf("no training scope")
		}
		plan, err := plans.TrainingPlan(ctx, task)
		if err != nil || !b.hasTask(p, plan) {
			return fmt.Errorf("home grace training Pod changed")
		}
		job, found, err := client.GetObject(ctx, project.JobResource, ns, training.Name(plan))
		if err != nil || !found || obj(job, "metadata")["deletionTimestamp"] != nil || obj(job, "spec")["suspend"] == true || training.MatchJob(plan, job) != nil {
			return fmt.Errorf("home grace training Job changed")
		}
	} else if !b.hasParent(p) {
		return fmt.Errorf("home grace workspace changed")
	}
	return nil
}
