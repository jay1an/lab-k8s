package admission

import (
	"context"
	"fmt"
	"regexp"
	"strconv"
	"strings"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/project"
)

var uuidPattern = regexp.MustCompile(`^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$`)

// controllerAccounts are the only workload controllers allowed to create
// objects in a workspace namespace.
var controllerAccounts = map[string]string{
	"deployment-controller":  "ReplicaSet",
	"replicaset-controller":  "Pod",
	"statefulset-controller": "Pod",
	"job-controller":         "Pod",
	"daemonset-controller":   "Pod",
}

// instance is the build and reservation identity carried on a managed pod.
type instance struct {
	BuildID       string
	ReservationID string
	SpecRevision  int64
}

// instanceFromLabels requires the protected labels. Without them the object
// cannot be tied to the reservation that admitted it, so it is refused rather
// than validated against "whatever is currently live".
func instanceFromLabels(labels map[string]string) (instance, error) {
	buildID := labels["lab.example/build-id"]
	reservationID := labels["lab.example/reservation-id"]
	revisionRaw := labels["lab.example/spec-revision"]
	if buildID == "" || reservationID == "" || revisionRaw == "" {
		return instance{}, fmt.Errorf("the workload is missing the trusted instance labels (build-id, reservation-id, spec-revision)")
	}
	if !uuidPattern.MatchString(buildID) || !uuidPattern.MatchString(reservationID) {
		return instance{}, fmt.Errorf("the workload instance labels are not canonical UUIDs")
	}
	revision, err := strconv.ParseInt(revisionRaw, 10, 64)
	if err != nil || revision < 1 {
		return instance{}, fmt.Errorf("spec-revision %q is not a positive integer", revisionRaw)
	}
	return instance{BuildID: buildID, ReservationID: reservationID, SpecRevision: revision}, nil
}

func (h *Handler) verifyBinding(ctx context.Context, w *Workload, info namespaceInfo, caller string) (string, error) {
	workspaceID := w.PodLabels[project.WorkspaceIDLabel]
	if !uuidPattern.MatchString(workspaceID) {
		return "", fmt.Errorf("workspace binding label %s is missing or not a canonical workspace UUID", project.WorkspaceIDLabel)
	}
	if owner := w.PodLabels[project.OwnerIDLabel]; owner != "" && owner != info.Owner {
		return "", fmt.Errorf("workload claims owner %q but the namespace belongs to another account", owner)
	}
	// A shared provisioner ServiceAccount and a copyable label are not proof of
	// identity on their own: the object must also sit in the owner's namespace
	// and, for controller-created children, chain back to an admitted parent.
	if err := h.verifyOwnerChain(ctx, w, info.Owner); err != nil {
		return "", err
	}
	if caller == "controller" && len(w.OwnerRefs) == 0 {
		return "", fmt.Errorf("controller %q created an object without an ownerReference", w.Kind)
	}
	return workspaceID, nil
}

func (h *Handler) verifyOwnerChain(ctx context.Context, w *Workload, owner string) error {
	ref, ok := controllerRef(w.OwnerRefs)
	if !ok {
		if len(w.OwnerRefs) == 0 {
			return nil
		}
		return fmt.Errorf("ownerReferences do not name a controller")
	}
	switch ref.Kind {
	case "ReplicaSet":
		parent, found, err := h.Client.GetObject(ctx, project.ReplicaSetResource, w.Namespace, ref.Name)
		if err != nil {
			return fmt.Errorf("resolve owner %s/%s: %w", ref.Kind, ref.Name, err)
		}
		if !found {
			return fmt.Errorf("owner %s/%s not found", ref.Kind, ref.Name)
		}
		if err := checkLabel(parent, project.OwnerIDLabel, owner); err != nil {
			return err
		}
		return h.verifyTemplateOwner(ctx, parent, w)
	case "Deployment", "StatefulSet", "DaemonSet", "Job":
		resource := map[string]kube.Resource{
			"Deployment": project.DeploymentResource, "StatefulSet": project.StatefulSetResource,
			"DaemonSet": kube.GroupVersion("apps", "v1", "daemonsets"), "Job": project.JobResource,
		}[ref.Kind]
		parent, found, err := h.Client.GetObject(ctx, resource, w.Namespace, ref.Name)
		if err != nil {
			return fmt.Errorf("resolve owner %s/%s: %w", ref.Kind, ref.Name, err)
		}
		if !found {
			return fmt.Errorf("owner %s/%s not found", ref.Kind, ref.Name)
		}
		if err := checkLabel(parent, project.OwnerIDLabel, owner); err != nil {
			return err
		}
		return h.verifyTemplateOwner(ctx, parent, w)
	default:
		return fmt.Errorf("workloads may not be owned by a %q", ref.Kind)
	}
}

func (h *Handler) verifyTemplateOwner(_ context.Context, parent map[string]any, w *Workload) error {
	meta := mapOf(parent, "metadata")
	labels := stringMap(meta["labels"])
	if owner := labels[project.OwnerIDLabel]; owner != "" && owner != w.PodLabels[project.OwnerIDLabel] {
		return fmt.Errorf("parent owner %q does not match the pod owner", owner)
	}
	template := mapOf(mapOf(parent, "spec"), "template")
	parentLabels := stringMap(mapOf(template, "metadata")["labels"])
	if parentLabels[project.WorkspaceIDLabel] != w.PodLabels[project.WorkspaceIDLabel] {
		return fmt.Errorf("parent workload is bound to a different workspace")
	}
	return nil
}

func (h *Handler) classify(info userInfo) (string, []string, error) {
	username := info.Username
	if strings.HasPrefix(username, "system:serviceaccount:") {
		parts := strings.Split(strings.TrimPrefix(username, "system:serviceaccount:"), ":")
		if len(parts) != 2 {
			return "", nil, fmt.Errorf("unrecognised service account identity %q", username)
		}
		namespace, account := parts[0], parts[1]
		switch {
		case namespace == h.ProvisionerNamespace && account == h.ProvisionerServiceAccount:
			return "provisioner", nil, nil
		case namespace == h.Namespace && account == h.ServiceAccount:
			return "runtime", nil, nil
		case h.ExchangePublisherNamespace != "" && namespace == h.ExchangePublisherNamespace && account == h.ExchangePublisherServiceAccount:
			return "exchange-publisher", nil, nil
		case h.exchangeDAVPublisherConfigured() && namespace == h.ExchangeDAVPublisherNamespace && account == h.ExchangeDAVPublisherServiceAccount:
			return "exchange-dav-publisher", nil, nil
		case namespace == "kube-system" && controllerAccounts[account] != "":
			return "controller", nil, nil
		default:
			return "", nil, fmt.Errorf("service account %s/%s may not create workloads in a workspace namespace", namespace, account)
		}
	}
	if hasGroup(info.Groups, "system:masters") && h.AllowHumanAdmins {
		return "admin", []string{"workload created by a cluster administrator outside the Coder provisioning path"}, nil
	}
	return "", nil, fmt.Errorf("only the Coder provisioner may create workloads in a workspace namespace")
}

func controllerRef(refs []OwnerRef) (OwnerRef, bool) {
	for _, ref := range refs {
		if ref.Controller != nil && *ref.Controller {
			return ref, true
		}
	}
	if len(refs) > 0 {
		return refs[0], true
	}
	return OwnerRef{}, false
}

func checkLabel(obj map[string]any, key, want string) error {
	labels := stringMap(mapOf(obj, "metadata")["labels"])
	if got := labels[key]; got != "" && got != want {
		return fmt.Errorf("parent object label %s=%q does not match the namespace owner", key, got)
	}
	return nil
}

func hasGroup(groups []string, want string) bool {
	for _, group := range groups {
		if group == want {
			return true
		}
	}
	return false
}
