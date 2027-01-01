package admission

import (
	"context"
	"encoding/json"
	"reflect"
	"slices"
	"time"

	"lab.example.org/lab-runtime/internal/decision"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
	"lab.example.org/lab-runtime/internal/training"
)

const jobController = "system:serviceaccount:kube-system:job-controller"

// Kubernetes removes its own tracking finalizer during termination. The only
// allowed change here is that exact removal, including on a suspended account.
func taskTrackingRemoval(old, obj map[string]any) bool {
	a, b := cloneMap(old), cloneMap(obj)
	ma, mb := mapOf(a, "metadata"), mapOf(b, "metadata")
	if ma == nil || mb == nil || !training.ValidID(training.UID(old)) {
		return false
	}
	const tracking = "batch.kubernetes.io/job-tracking"
	if reflect.DeepEqual(ma["finalizers"], []any{tracking}) {
		if mb["finalizers"] != nil && !reflect.DeepEqual(mb["finalizers"], []any{}) {
			return false
		}
	} else if ma["deletionTimestamp"] == nil ||
		!(reflect.DeepEqual(ma["finalizers"], []any{tracking, "foregroundDeletion"}) ||
			reflect.DeepEqual(ma["finalizers"], []any{"foregroundDeletion", tracking})) ||
		!reflect.DeepEqual(mb["finalizers"], []any{"foregroundDeletion"}) {
		return false
	}
	for _, meta := range []map[string]any{ma, mb} {
		delete(meta, "finalizers")
		delete(meta, "managedFields")
		delete(meta, "resourceVersion")
	}
	return reflect.DeepEqual(a, b)
}

func (h *Handler) trainingReview(ctx context.Context, req *admissionRequest, resp *admissionResponse, info namespaceInfo) *admissionResponse {
	if req.Kind.Kind != "Job" && req.Kind.Kind != "Pod" {
		return nil
	}
	var obj, old map[string]any
	_ = json.Unmarshal(req.Object, &obj)
	if req.Operation == "UPDATE" {
		_ = json.Unmarshal(req.OldObject, &old)
	}
	if !training.IsTask(obj) && !training.IsTask(old) {
		return nil
	}
	deny := func(reason string) *admissionResponse { return h.deny(resp, decision.CodeSecurityRule, reason) }
	id := training.ID(obj)
	if !training.ValidID(id) || req.Namespace != policy.NamespaceFor(info.Owner) || req.Kind.Version != "v1" ||
		obj["kind"] != req.Kind.Kind || req.Resource.Version != "v1" {
		return deny("invalid training object")
	}
	caller := req.UserInfo.Username
	isJob := req.Kind.Kind == "Job"
	if isJob {
		if req.Kind.Group != "batch" || req.Resource.Resource != "jobs" || req.Resource.Group != "batch" {
			return deny("invalid training resource")
		}
		if req.Operation == "UPDATE" && caller == gcUsername {
			return h.reviewGCUpdate(req, resp)
		}
		if h.Namespace == "" || h.ServiceAccount == "" || caller != "system:serviceaccount:"+h.Namespace+":"+h.ServiceAccount {
			return deny("training is restricted to Runtime")
		}
	} else {
		if req.Kind.Group != "" || req.Resource.Resource != "pods" || req.Resource.Group != "" {
			return deny("invalid training Pod resource")
		}
		if req.Operation == "UPDATE" && caller == gcUsername && training.ManagedPod(old, info.Owner) {
			// A training Pod can now have a dependent storage handoff. GC
			// removes only its foreground finalizer, even after suspension.
			return h.reviewGCUpdate(req, resp)
		}
		if caller != jobController {
			return deny("training Pod requires the Job controller")
		}
		if req.Operation == "UPDATE" && training.ManagedPod(old, info.Owner) && taskTrackingRemoval(old, obj) {
			return resp
		}
		if req.Operation != "CREATE" {
			return deny("training Pods are immutable")
		}
	}
	if h.TrainingPolicy == nil || h.Client == nil || info.Suspended || (!(h.ManagedStudents && info.ManagedTraining) && !slices.Contains(h.TrainingOwners, info.Owner)) ||
		info.HomeClaim != policy.HomeClaimFor(info.Owner) {
		return deny("training is disabled for this account")
	}
	p, err := h.TrainingPolicy.TrainingPlan(ctx, id)
	if err != nil {
		return h.deny(resp, decision.CodePolicyUnavailable, "cannot confirm training plan")
	}
	p = training.ForObject(p, obj)
	now := time.Now()
	if h.Now != nil {
		now = h.Now()
	}
	if p.Owner != info.Owner || p.ID != id || !training.Valid(p) || p.Status == "stopping" || !now.Before(p.Deadline) ||
		p.PodUID != "" {
		return deny("training plan is not eligible")
	}
	if e := p.Exchange; e != nil && (info.ExchangePhase != "ready" || info.ExchangeStorageID != e.StorageID ||
		info.ExchangeGeneration != e.Generation || info.ExchangeUID != int64(p.UID) || info.ExchangeClaim != e.Claim() ||
		info.ExchangePVCUID != e.PVCUID || info.ExchangeVolumeHandle != e.VolumeHandle) {
		return deny("training exchange binding changed")
	}
	if err := training.CheckHome(ctx, h.Client, p); err != nil {
		return deny(err.Error())
	}
	if isJob {
		switch req.Operation {
		case "CREATE":
			if p.JobUID != "" || mapOf(obj, "spec")["suspend"] != true {
				return deny("new training Job must start suspended")
			}
		case "UPDATE":
			if p.JobUID == "" || training.MatchJob(p, old) != nil || mapOf(old, "spec")["suspend"] != true ||
				mapOf(obj, "spec")["suspend"] != false || mapOf(old, "metadata")["deletionTimestamp"] != nil {
				return deny("only an enrolled suspended Job may start")
			}
		default:
			return deny("invalid training transition")
		}
		if err := training.MatchJob(p, obj); err != nil {
			return deny(err.Error())
		}
		return resp
	}
	if p.JobUID == "" {
		return deny("unregistered training Job")
	}
	parent, found, err := h.Client.GetObject(ctx, project.JobResource, req.Namespace, training.Name(p))
	if err != nil || !found || training.MatchJob(p, parent) != nil || mapOf(parent, "spec")["suspend"] != false ||
		mapOf(parent, "metadata")["deletionTimestamp"] != nil {
		return deny("training Job unavailable")
	}
	if err := training.MatchPod(p, obj, false); err != nil {
		return deny(err.Error())
	}
	return resp
}
