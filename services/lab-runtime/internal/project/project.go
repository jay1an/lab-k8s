// Package project renders the Kubernetes objects implied by the trusted
// desired state.
//
// Rendering is pure: no API calls and no side effects, so the objects can be
// diffed, reviewed and unit tested. The controller is the only component that
// applies them.
package project

import (
	"strconv"
	"strings"

	"lab.example.org/lab-runtime/internal/desired"
	"lab.example.org/lab-runtime/internal/kube"
)

// FieldManager is the server-side apply owner used for every projected object.
const FieldManager = "lab-runtime"

// The shared job is installed separately. A new student's Home opts in via
// its PVC, so Runtime need not change Longhorn volumes or create a schedule.
const (
	HomeDailyGroup  = "coder-home"
	HomeDailyLabel  = "recurring-job-group.longhorn.io/" + HomeDailyGroup
	RecurringSource = "recurring-job.longhorn.io/source"
)

// Object is one reconciled resource.
type Object struct {
	Resource  kube.Resource
	Namespace string
	Name      string
	Body      map[string]any
}

var (
	NamespaceResource   = kube.Resource{Version: "v1", Plural: "namespaces"}
	QuotaResource       = kube.Core("resourcequotas")
	LimitRangeResource  = kube.Core("limitranges")
	ServiceAccountRes   = kube.Core("serviceaccounts")
	RoleBindingResource = kube.GroupVersion("rbac.authorization.k8s.io", "v1", "rolebindings")
	NetworkPolicyRes    = kube.GroupVersion("networking.k8s.io", "v1", "networkpolicies")
	PodResource         = kube.Core("pods")
	DeploymentResource  = kube.GroupVersion("apps", "v1", "deployments")
	ReplicaSetResource  = kube.GroupVersion("apps", "v1", "replicasets")
	StatefulSetResource = kube.GroupVersion("apps", "v1", "statefulsets")
	DaemonSetResource   = kube.GroupVersion("apps", "v1", "daemonsets")
	JobResource         = kube.GroupVersion("batch", "v1", "jobs")
	CronJobResource     = kube.GroupVersion("batch", "v1", "cronjobs")
	PVClaimResource     = kube.Core("persistentvolumeclaims")
	PVResource          = kube.Core("persistentvolumes")
)

// Labels applied to every user namespace. Admission trusts
// ManagedByLabel+OwnerIDLabel together with the namespace-bound provisioner
// RoleBinding; neither value is settable from a workspace template parameter.
const (
	ManagedByLabel            = "lab.example/managed-by"
	ManagedByValue            = "lab-runtime"
	OwnerIDLabel              = "lab.example/owner-id"
	OwnerTierLabel            = "lab.example/owner-tier"
	QuotaHashLabel            = "lab.example/quota-hash"
	SuspendedLabel            = "lab.example/suspended"
	RetiredLabel              = "lab.example/retired"
	PartOfLabel               = "app.kubernetes.io/part-of"
	PartOfValue               = "lab-coder"
	WorkspaceIDLabel          = "lab.example/workspace-id"
	HomeClaimAnno             = "lab.example/home-claim"
	ScratchClassAnno          = "lab.example/scratch-storage-class"
	WorkspaceIDsAnno          = "lab.example/workspace-ids"
	RevisionAnno              = "lab.example/revision"
	HomeReadyAnno             = "lab.example/home-ready"
	TrainingAnno              = "lab.example/managed-training"
	ProjectViewAnno           = "lab.example/project-view-id"
	ProjectUIDAnno            = "lab.example/project-view-uid"
	ProjectHandleAnno         = "lab.example/project-view-volume"
	CloudModeAnno             = "lab.example/managed-cloud"
	GeneratedAtAnno           = "lab.example/generated-at"
	ExchangeEnabledAnno       = "lab.example/exchange-enabled"
	ExchangeStorageAnno       = "lab.example/exchange-storage-id"
	ExchangeClaimAnno         = "lab.example/exchange-claim"
	ExchangePhaseAnno         = "lab.example/exchange-phase"
	ExchangeGenerationAnno    = "lab.example/exchange-generation"
	ExchangeUIDAnno           = "lab.example/exchange-uid"
	ExchangePVCUIDAnno        = "lab.example/exchange-pvc-uid"
	ExchangeVolumeHandleAnno  = "lab.example/exchange-volume-handle"
	ExchangeMountStateAnno    = "lab.example/exchange-mount-state"
	StorageIDLabel            = "lab.example/storage-id"
	ExchangeGenerationLabel   = "lab.example/exchange-generation"
	BootstrapGenerationLabel  = "lab.example/generation"
	DAVAppLabel               = "app"
	DAVAppValue               = "lab-exchange-dav"
	ExchangeBootstrapAppValue = "lab-exchange-bootstrap"
	ExchangeStorageClass      = "lab-exchange-longhorn"
)

// UserObjects returns every object that belongs to one user, in apply order.
func UserObjects(state *desired.State, user desired.User) []Object {
	namespace := desired.Namespace(user.UserID)
	labels := map[string]any{
		PartOfLabel:                          PartOfValue,
		ManagedByLabel:                       ManagedByValue,
		OwnerIDLabel:                         user.UserID,
		OwnerTierLabel:                       user.Tier,
		QuotaHashLabel:                       user.Hash(),
		"pod-security.kubernetes.io/enforce": "restricted",
		"pod-security.kubernetes.io/enforce-version": "latest",
		"pod-security.kubernetes.io/warn":            "restricted",
		"pod-security.kubernetes.io/audit":           "restricted",
	}
	if user.Status == desired.StatusSuspended {
		labels[SuspendedLabel] = "true"
	}
	annotations := map[string]any{
		GeneratedAtAnno: state.GeneratedAt.UTC().Format("2006-01-02T15:04:05Z"),
		RevisionAnno:    strconv.FormatInt(user.Revision, 10),
		HomeReadyAnno:   strconv.FormatBool(user.HomeReady),
	}
	if user.ManagedStudent {
		annotations[TrainingAnno] = strconv.FormatBool(user.Quota.Training && user.Status == desired.StatusActive)
		if user.ProjectViewID != "" {
			annotations[ProjectViewAnno] = user.ProjectViewID
			annotations[ProjectUIDAnno] = strconv.FormatInt(user.Home.UID, 10)
			annotations[ProjectHandleAnno] = user.Home.Volume
			annotations[CloudModeAnno] = "projects-only"
		} else if user.CloudMode != "" {
			annotations[CloudModeAnno] = user.CloudMode
		}
	}
	if user.Home.Claim != "" {
		annotations[HomeClaimAnno] = user.Home.Claim
	}
	if user.Scratch.StorageClass != "" {
		annotations[ScratchClassAnno] = user.Scratch.StorageClass
	}
	if ids := user.ActiveWorkspaceIDs(); len(ids) > 0 {
		annotations[WorkspaceIDsAnno] = strings.Join(ids, ",")
	}
	if user.Exchange != nil {
		annotations[ExchangeStorageAnno] = user.Exchange.StorageID
		annotations[ExchangeClaimAnno] = user.Exchange.Claim
		annotations[ExchangePhaseAnno] = user.Exchange.Phase
		annotations[ExchangeGenerationAnno] = strconv.FormatInt(user.Exchange.Generation, 10)
		annotations[ExchangeUIDAnno] = strconv.FormatInt(user.Exchange.PosixUID, 10)
		if user.Exchange.PVCUID != "" {
			annotations[ExchangePVCUIDAnno] = user.Exchange.PVCUID
		}
		if user.Exchange.VolumeHandle != "" {
			annotations[ExchangeVolumeHandleAnno] = user.Exchange.VolumeHandle
		}
		if user.ExchangeMountState != "" {
			annotations[ExchangeMountStateAnno] = user.ExchangeMountState
		}
	}

	objects := []Object{{
		Resource: NamespaceResource,
		Name:     namespace,
		Body: map[string]any{
			"apiVersion": "v1",
			"kind":       "Namespace",
			"metadata": map[string]any{
				"name":        namespace,
				"labels":      labels,
				"annotations": annotations,
			},
		},
	}}
	objects = append(objects, quotaObject(user), limitRangeObject(user), roleBindingObject(state, user))
	objects = append(objects, networkPolicies(state, user)...)
	objects = append(objects, homeObjects(user)...)
	objects = append(objects, ssdObjects(user, state.SSDStorageClass)...)
	return objects
}

func roleBindingObject(state *desired.State, user desired.User) Object {
	namespace := desired.Namespace(user.UserID)
	clusterRole := state.Provisioner.ClusterRole
	if clusterRole == "" {
		clusterRole = "lab-runtime-provisioner"
	}
	return Object{
		Resource:  RoleBindingResource,
		Namespace: namespace,
		Name:      "lab-runtime-provisioner",
		Body: map[string]any{
			"apiVersion": "rbac.authorization.k8s.io/v1",
			"kind":       "RoleBinding",
			"metadata": map[string]any{
				"name":      "lab-runtime-provisioner",
				"namespace": namespace,
				"labels":    map[string]any{PartOfLabel: PartOfValue, ManagedByLabel: ManagedByValue},
			},
			"roleRef": map[string]any{
				"apiGroup": "rbac.authorization.k8s.io",
				"kind":     "ClusterRole",
				"name":     clusterRole,
			},
			"subjects": []any{map[string]any{
				"kind":      "ServiceAccount",
				"name":      state.Provisioner.ServiceAccount,
				"namespace": state.Provisioner.Namespace,
			}},
		},
	}
}
