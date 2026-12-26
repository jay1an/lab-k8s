// Package project renders the Kubernetes objects implied by the trusted
// desired state.
//
// Rendering is pure: no API calls and no side effects, so the objects can be
// diffed, reviewed and unit tested. The controller is the only component that
// applies them.
package project

import (
	_ "embed"
	"encoding/json"
	"fmt"
	"net"
	"strconv"
	"strings"

	"lab.example.org/lab-runtime/internal/desired"
	"lab.example.org/lab-runtime/internal/kube"
)

// FieldManager is the server-side apply owner used for every projected object.
const FieldManager = "lab-runtime"

// DAVBurstMilliCPU is the optional per-volume limit for a ready exchange.
// The 100m request and the owner's interactive budget stay unchanged.
const DAVBurstMilliCPU = 1000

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

// homeObjects renders the owner's single Longhorn Home claim. It is created
// before HomeReady and never carries an ownerReference, so stopping/deleting a
// workspace cannot delete or detach it.
func homeObjects(user desired.User) []Object {
	longhorn := user.Home.BackendKind == "longhorn" || user.Home.Enforce == "longhorn" ||
		user.Home.StorageClass == "lab-home-longhorn"
	if !longhorn || user.Home.Claim == "" {
		return nil
	}
	namespace := desired.Namespace(user.UserID)
	size := user.Home.Requested
	if user.Quota.HomeStorageBytes > size {
		size = user.Quota.HomeStorageBytes
	}
	if size <= 0 {
		return nil
	}
	class := user.Home.StorageClass
	if class == "" {
		class = "lab-home-longhorn"
	}
	labels := map[string]any{PartOfLabel: PartOfValue, ManagedByLabel: ManagedByValue,
		OwnerIDLabel: user.UserID, "lab.example/home-backend": "longhorn"}
	if user.ManagedStudent && class == "lab-home-longhorn" {
		labels[RecurringSource] = "enabled"
		labels[HomeDailyLabel] = "enabled"
	}
	return []Object{{
		Resource:  PVClaimResource,
		Namespace: namespace,
		Name:      user.Home.Claim,
		Body: map[string]any{
			"apiVersion": "v1", "kind": "PersistentVolumeClaim",
			"metadata": map[string]any{"name": user.Home.Claim, "namespace": namespace, "labels": labels},
			"spec": map[string]any{
				"accessModes":      []any{"ReadWriteMany"},
				"storageClassName": class,
				"volumeMode":       "Filesystem",
				"resources":        map[string]any{"requests": map[string]any{"storage": bytesQuantity(size)}},
			},
		},
	}}
}

// ssdObjects renders the owner's single Retain RWX NFS CSI volume and its
// claim. It only runs after the backend reported ready; a second workspace of
// the same owner reuses the same objects instead of creating another disk.
func ssdObjects(user desired.User, ssdClass string) []Object {
	ssd := user.SSD
	if ssd == nil || !ssd.BackendReady || ssd.Claim == "" || ssd.PV == "" ||
		ssd.NFSServer == "" || ssd.NFSPath == "" || ssd.UID <= 0 || ssd.GID <= 0 || ssd.CapacityBytes <= 0 {
		return nil
	}
	namespace := desired.Namespace(user.UserID)
	labels := map[string]any{
		PartOfLabel: PartOfValue, ManagedByLabel: ManagedByValue,
		OwnerIDLabel: user.UserID, "lab.example/ssd-space-id": ssd.SpaceID,
	}
	capacity := bytesQuantity(ssd.CapacityBytes)
	pv := Object{
		Resource: PVResource,
		Name:     ssd.PV,
		Body: map[string]any{
			"apiVersion": "v1", "kind": "PersistentVolume",
			"metadata": map[string]any{"name": ssd.PV, "labels": labels},
			"spec": map[string]any{
				"capacity":                      map[string]any{"storage": capacity},
				"accessModes":                   []any{"ReadWriteMany"},
				"persistentVolumeReclaimPolicy": "Retain",
				"storageClassName":              ssdClass,
				"volumeMode":                    "Filesystem",
				"csi": map[string]any{
					"driver":       "nfs.csi.k8s.io",
					"volumeHandle": ssd.NFSServer + "#" + ssd.NFSPath,
					"volumeAttributes": map[string]any{
						"server": ssd.NFSServer, "share": ssd.NFSPath,
					},
				},
			},
		},
	}
	pvc := Object{
		Resource:  PVClaimResource,
		Namespace: namespace,
		Name:      ssd.Claim,
		Body: map[string]any{
			"apiVersion": "v1", "kind": "PersistentVolumeClaim",
			"metadata": map[string]any{"name": ssd.Claim, "namespace": namespace, "labels": labels},
			"spec": map[string]any{
				"accessModes":      []any{"ReadWriteMany"},
				"storageClassName": ssdClass,
				"volumeName":       ssd.PV,
				"resources":        map[string]any{"requests": map[string]any{"storage": capacity}},
			},
		},
	}
	return []Object{pv, pvc}
}

func quotaObject(user desired.User) Object {
	namespace := desired.Namespace(user.UserID)
	hard := map[string]any{}
	if user.Status == desired.StatusSuspended {
		// A suspended account keeps its namespace and home claim but may not
		// run new workloads.
		hard["pods"] = "0"
		hard["requests.cpu"] = "0"
		hard["requests.memory"] = "0"
		hard["limits.cpu"] = "0"
		hard["limits.memory"] = "0"
		hard["requests.nvidia.com/gpu"] = "0"
		hard["limits.nvidia.com/gpu"] = "0"
		hard["persistentvolumeclaims"] = "0"
		hard["requests.storage"] = "0"
	} else {
		q := user.Quota
		// Every dimension is written even when it is zero: omitting a zero
		// would leave that resource unlimited, which is the opposite of a
		// zero budget for a brand new account.
		hard["requests.cpu"] = milliCPU(q.CPUMillicores)
		hard["limits.cpu"] = milliCPU(q.CPUMillicores)
		hard["requests.memory"] = bytesQuantity(q.MemoryBytes)
		hard["limits.memory"] = bytesQuantity(q.MemoryBytes)
		// ResourceQuota cannot separate GPU models; the per-pool split is
		// enforced by admission against the trusted binding and grant.
		hard["requests.nvidia.com/gpu"] = strconv.Itoa(q.GPUTotal)
		hard["limits.nvidia.com/gpu"] = strconv.Itoa(q.GPUTotal)
		// A tiny management overhead lets the controlled Home init Pod run for
		// an owner with no workspace entitlement. Ordinary pods still need a
		// policy allow decision, so this does not grant user CPU/GPU.
		pods := q.Pods
		// One batch Pod can coexist with the workspace. It is charged
		// against the unchanged CPU, memory and GPU limits by Policy.
		if q.Training {
			pods++
		}
		reqCPU, limCPU := q.CPUMillicores, q.CPUMillicores
		reqMemory, limMemory := q.MemoryBytes, q.MemoryBytes
		var graceDisk int64
		if user.Home.BackendKind == "longhorn" || user.Home.Enforce == "longhorn" {
			// After initialization reuse the same management slot. The
			// optional grace Pod must fit LimitRange even at full usage.
			pods++
			reqCPU += 50
			limCPU += 50
			reqMemory += 64 << 20
			limMemory += 64 << 20
			if q.HomeGrace && user.Home.Initialized && user.Home.Ready {
				reqCPU += 50
				limCPU += 50
				reqMemory += 64 << 20
				limMemory += 64 << 20
				graceDisk = 1 << 20
			}
		}
		hasDAV := user.Exchange != nil || user.ProjectViewID != ""
		if hasDAV {
			// One independent single-replica DAV Pod per owner. It is counted
			// once even when the owner has several workspaces; the workspace
			// container's own ephemeral request/limit are included in the
			// ceiling so adding DAV cannot block the existing workload.
			pods++
			reqCPU += 100
			if user.ProjectViewID != "" || user.Exchange.Phase == "ready" {
				limCPU += DAVBurstMilliCPU
			} else {
				limCPU += 250
			}
			reqMemory += 128 << 20
			limMemory += 256 << 20
			baseReqEph := q.ScratchBytes
			if baseReqEph < 128<<20 {
				baseReqEph = 128 << 20
			}
			baseLimEph := q.ScratchBytes
			if baseLimEph < 1<<30 {
				baseLimEph = 1 << 30
			}
			if q.Training {
				baseReqEph += 128 << 20
				baseLimEph += 1 << 30
			}
			hard["requests.ephemeral-storage"] = bytesQuantity(baseReqEph + (64 << 20) + graceDisk)
			hard["limits.ephemeral-storage"] = bytesQuantity(baseLimEph + (128 << 20) + graceDisk)
		}
		hard["pods"] = strconv.Itoa(pods)
		hard["requests.cpu"] = milliCPU(reqCPU)
		hard["limits.cpu"] = milliCPU(limCPU)
		hard["requests.memory"] = bytesQuantity(reqMemory)
		hard["limits.memory"] = bytesQuantity(limMemory)
		// Home claim plus, when registered, the owner's one personal SSD claim.
		// The quota counts both claims and the sum of both capacities; additional
		// workspaces of the same owner never add another claim.
		claims := 0
		storage := q.HomeStorageBytes
		if q.HomeStorageBytes > 0 {
			claims++
		}
		if user.SSD != nil && user.SSD.CapacityBytes > 0 {
			claims++
			storage += user.SSD.CapacityBytes
		}
		if user.Exchange != nil {
			claims++
			storage += user.Exchange.CapacityBytes
		}
		// Server-approved public models/datasets each reserve one fixed 1Gi
		// Kubernetes claim request. This is accounting only, not NAS capacity.
		seenPublic := map[string]bool{}
		for _, claim := range user.PublicVolumeClaims {
			if (claim != "models" && claim != "datasets") || seenPublic[claim] {
				continue
			}
			seenPublic[claim] = true
			claims++
			storage += 1 << 30
		}
		if claims > 0 {
			hard["persistentvolumeclaims"] = strconv.Itoa(claims)
			hard["requests.storage"] = bytesQuantity(storage)
		} else {
			hard["persistentvolumeclaims"] = "0"
			hard["requests.storage"] = "0"
		}
		if q.Training && !hasDAV {
			hard["requests.ephemeral-storage"] = bytesQuantity(q.ScratchBytes + (128 << 20) + graceDisk)
		} else if q.ScratchBytes > 0 && !hasDAV {
			hard["requests.ephemeral-storage"] = bytesQuantity(q.ScratchBytes + graceDisk)
		}
	}
	return Object{
		Resource:  QuotaResource,
		Namespace: namespace,
		Name:      "lab-runtime-budget",
		Body: map[string]any{
			"apiVersion": "v1",
			"kind":       "ResourceQuota",
			"metadata": map[string]any{
				"name":      "lab-runtime-budget",
				"namespace": namespace,
				"labels":    map[string]any{PartOfLabel: PartOfValue, ManagedByLabel: ManagedByValue},
			},
			"spec": map[string]any{"hard": hard},
		},
	}
}

func limitRangeObject(user desired.User) Object {
	namespace := desired.Namespace(user.UserID)
	return Object{
		Resource:  LimitRangeResource,
		Namespace: namespace,
		Name:      "lab-runtime-limits",
		Body: map[string]any{
			"apiVersion": "v1",
			"kind":       "LimitRange",
			"metadata": map[string]any{
				"name":      "lab-runtime-limits",
				"namespace": namespace,
				"labels":    map[string]any{PartOfLabel: PartOfValue, ManagedByLabel: ManagedByValue},
			},
			"spec": map[string]any{
				"limits": []any{map[string]any{
					"type": "Container",
					"max": map[string]any{
						"cpu":    "32",
						"memory": "128Gi",
					},
					"min": map[string]any{
						"cpu":    "100m",
						"memory": "128Mi",
					},
					"defaultRequest": map[string]any{
						"cpu":    "500m",
						"memory": "1Gi",
					},
					"default": map[string]any{
						"cpu":    "1",
						"memory": "2Gi",
					},
				}},
			},
		},
	}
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

func networkPolicies(state *desired.State, user desired.User) []Object {
	namespace := desired.Namespace(user.UserID)
	gateway := ""
	if ip := net.ParseIP(strings.TrimSpace(state.WorkspacePublicGateway)); ip != nil && ip.To4() != nil {
		gateway = ip.String()
	}
	labels := map[string]any{PartOfLabel: PartOfValue, ManagedByLabel: ManagedByValue}
	deny := Object{
		Resource:  NetworkPolicyRes,
		Namespace: namespace,
		Name:      "lab-runtime-default-deny",
		Body: map[string]any{
			"apiVersion": "networking.k8s.io/v1",
			"kind":       "NetworkPolicy",
			"metadata": map[string]any{
				"name":      "lab-runtime-default-deny",
				"namespace": namespace,
				"labels":    labels,
			},
			"spec": map[string]any{
				"podSelector": map[string]any{},
				"policyTypes": []any{"Ingress", "Egress"},
			},
		},
	}

	workspaceSelector := map[string]any{"matchLabels": map[string]any{"app": "coder-workspace"}}
	coderNamespace := state.Coder.Namespace
	coderSelector := map[string]any{"matchLabels": map[string]any{"app": "coder"}}
	if state.Coder.ServiceLabel != "" {
		coderSelector = map[string]any{"matchLabels": map[string]any{"app": state.Coder.ServiceLabel}}
	}
	port := state.Coder.ServicePort

	allowed := Object{
		Resource:  NetworkPolicyRes,
		Namespace: namespace,
		Name:      "lab-runtime-workspace",
		Body: map[string]any{
			"apiVersion": "networking.k8s.io/v1",
			"kind":       "NetworkPolicy",
			"metadata": map[string]any{
				"name":      "lab-runtime-workspace",
				"namespace": namespace,
				"labels":    labels,
			},
			"spec": map[string]any{
				"podSelector": workspaceSelector,
				"policyTypes": []any{"Ingress", "Egress"},
				"ingress": []any{
					map[string]any{
						"from":  []any{map[string]any{"podSelector": map[string]any{"matchLabels": map[string]any{"app": "coder-workspace"}}}},
						"ports": []any{map[string]any{"protocol": "TCP"}},
					},
					map[string]any{
						"from": []any{map[string]any{
							"namespaceSelector": map[string]any{"matchLabels": map[string]any{"kubernetes.io/metadata.name": coderNamespace}},
							"podSelector":       coderSelector,
						}},
						"ports": []any{map[string]any{"protocol": "TCP"}},
					},
				},
				"egress": []any{
					map[string]any{
						"to":    []any{map[string]any{"podSelector": map[string]any{"matchLabels": map[string]any{"app": "coder-workspace"}}}},
						"ports": []any{map[string]any{"protocol": "TCP"}},
					},
					map[string]any{
						"to": []any{map[string]any{
							"namespaceSelector": map[string]any{"matchLabels": map[string]any{"kubernetes.io/metadata.name": "kube-system"}},
							"podSelector":       map[string]any{"matchLabels": map[string]any{"k8s-app": "kube-dns"}},
						}},
						"ports": []any{
							map[string]any{"protocol": "UDP", "port": 53},
							map[string]any{"protocol": "TCP", "port": 53},
						},
					},
					map[string]any{
						"to": []any{map[string]any{
							"namespaceSelector": map[string]any{"matchLabels": map[string]any{"kubernetes.io/metadata.name": coderNamespace}},
							"podSelector":       coderSelector,
						}},
						"ports": []any{map[string]any{"protocol": "TCP", "port": port}},
					},
				},
			},
		},
	}
	if gateway != "" {
		rule := map[string]any{"to": []any{map[string]any{"ipBlock": map[string]any{
			"cidr": gateway + "/32"}}}, "ports": []any{map[string]any{"protocol": "TCP", "port": 443}}}
		allowed.Body["spec"].(map[string]any)["egress"] = append(
			allowed.Body["spec"].(map[string]any)["egress"].([]any), rule)
	}
	rules := []Object{deny, allowed}
	if user.ManagedStudent {
		rules = append(rules, studentPackages(user))
	}
	return rules
}

// New students use the same internal Python index as the initial cohort.
// Keep this separate from DNS/Coder rules: the selector must match a real
// workspace for this owner, never an initialization or training Pod.
func studentPackages(user desired.User) Object {
	const name = "lab-runtime-python-index"
	egress := []any{}
	if user.Status == desired.StatusActive {
		egress = append(egress, map[string]any{
			"to": []any{map[string]any{
				"namespaceSelector": map[string]any{"matchLabels": map[string]any{"kubernetes.io/metadata.name": "lab-python-index"}},
				"podSelector":       map[string]any{"matchLabels": map[string]any{"app": "lab-python-index"}},
			}},
			"ports": []any{map[string]any{"protocol": "TCP", "port": 8443}},
		})
	}
	return workspaceEgress(user, name, egress)
}

// Exclude special IPv4 networks, including Pod/Service ranges, and the
// lab's public VPN control host. The QA trial uses the same list.
//
//go:embed web_exceptions.json
var webExceptionsJSON []byte

var webExceptions = func() []string {
	var ranges []string
	if err := json.Unmarshal(webExceptionsJSON, &ranges); err != nil || len(ranges) == 0 {
		panic("invalid embedded web exceptions")
	}
	return ranges
}()

// PublicWeb owns a separate policy so disabling outbound web never removes
// DNS, Coder, package access or existing training policy. Always reconcile
// an empty grant on suspension or shutdown to withdraw a previous grant.
func PublicWeb(user desired.User, enabled bool) Object {
	egress := []any{}
	if enabled && user.Status == desired.StatusActive {
		egress = append(egress, map[string]any{
			"to": []any{map[string]any{"ipBlock": map[string]any{
				"cidr": "0.0.0.0/0", "except": webExceptions,
			}}},
			"ports": []any{
				map[string]any{"protocol": "TCP", "port": 80},
				map[string]any{"protocol": "TCP", "port": 443},
			},
		})
	}
	return workspaceEgress(user, "lab-runtime-public-web", egress)
}

func workspaceEgress(user desired.User, name string, egress []any) Object {
	ns := desired.Namespace(user.UserID)
	return Object{
		Resource: NetworkPolicyRes, Namespace: ns, Name: name,
		Body: map[string]any{
			"apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
			"metadata": map[string]any{"name": name, "namespace": ns,
				"labels": map[string]any{PartOfLabel: PartOfValue, ManagedByLabel: ManagedByValue, OwnerIDLabel: user.UserID}},
			"spec": map[string]any{
				"policyTypes": []any{"Egress"}, "egress": egress,
				"podSelector": map[string]any{
					"matchLabels":      map[string]any{"app": "coder-workspace", ManagedByLabel: ManagedByValue, OwnerIDLabel: user.UserID},
					"matchExpressions": []any{map[string]any{"key": "lab.example/workspace-id", "operator": "Exists"}},
				},
			},
		},
	}
}

// ParseMilliCPU converts a Kubernetes CPU quantity into millicores.
func ParseMilliCPU(quantity string) (int64, error) {
	if strings.HasSuffix(quantity, "m") {
		return strconv.ParseInt(strings.TrimSuffix(quantity, "m"), 10, 64)
	}
	if quantity == "" {
		return 0, fmt.Errorf("empty CPU quantity")
	}
	whole, frac, _ := strings.Cut(quantity, ".")
	if whole == "" {
		whole = "0"
	}
	base, err := strconv.ParseInt(whole, 10, 64)
	if err != nil {
		return 0, fmt.Errorf("invalid CPU quantity %q", quantity)
	}
	milli := base * 1000
	if frac != "" {
		if len(frac) > 3 {
			frac = frac[:3]
		}
		for len(frac) < 3 {
			frac += "0"
		}
		part, err := strconv.ParseInt(frac, 10, 64)
		if err != nil {
			return 0, fmt.Errorf("invalid CPU quantity %q", quantity)
		}
		milli += part
	}
	return milli, nil
}

// ParseMemoryBytes converts a Kubernetes memory quantity into bytes.
func ParseMemoryBytes(quantity string) (int64, error) {
	if quantity == "" {
		return 0, fmt.Errorf("empty memory quantity")
	}
	suffixes := []struct {
		suffix string
		factor int64
	}{
		{"Ki", 1024}, {"Mi", 1024 * 1024}, {"Gi", 1024 * 1024 * 1024}, {"Ti", 1024 * 1024 * 1024 * 1024},
		{"k", 1000}, {"M", 1000 * 1000}, {"G", 1000 * 1000 * 1000}, {"T", 1000 * 1000 * 1000 * 1000},
	}
	factor := int64(1)
	number := quantity
	for _, s := range suffixes {
		if strings.HasSuffix(quantity, s.suffix) {
			factor = s.factor
			number = strings.TrimSuffix(quantity, s.suffix)
			break
		}
	}
	value, err := strconv.ParseFloat(number, 64)
	if err != nil {
		return 0, fmt.Errorf("invalid memory quantity %q", quantity)
	}
	return int64(value * float64(factor)), nil
}

func milliCPU(v int64) string {
	if v == 0 {
		// An explicit "0" reads better than "0m" in a quota that is meant to
		// block the resource entirely.
		return "0"
	}
	return strconv.FormatInt(v, 10) + "m"
}

func bytesQuantity(v int64) string { return strconv.FormatInt(v, 10) }
