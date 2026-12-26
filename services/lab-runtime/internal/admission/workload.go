package admission

import (
	"encoding/json"
	"fmt"
	"sort"

	"lab.internal/resource-accounting"
)

// Workload is a normalised view of the object under admission.
type Workload struct {
	Kind        string
	Namespace   string
	Name        string
	Labels      map[string]string
	Annotations map[string]string
	OwnerRefs   []OwnerRef
	PodLabels   map[string]string
	PodSpec     PodSpec
	Replicas    *int
	Strategy    string
	MaxSurge    *string
}

// OwnerRef is a trimmed ownerReference.
type OwnerRef struct {
	APIVersion string `json:"apiVersion"`
	Kind       string `json:"kind"`
	Name       string `json:"name"`
	UID        string `json:"uid"`
	Controller *bool  `json:"controller"`
}

// PodSpec is the subset of a PodSpec the policy needs.
type PodSpec struct {
	NodeName                     string                `json:"nodeName"`
	RestartPolicy                string                `json:"restartPolicy"`
	ImagePullSecrets             []map[string]any      `json:"imagePullSecrets"`
	HostNetwork                  bool                  `json:"hostNetwork"`
	HostPID                      bool                  `json:"hostPID"`
	HostIPC                      bool                  `json:"hostIPC"`
	ShareProcessNamespace        *bool                 `json:"shareProcessNamespace"`
	AutomountServiceAccountToken *bool                 `json:"automountServiceAccountToken"`
	ServiceAccountName           string                `json:"serviceAccountName"`
	EnableServiceLinks           *bool                 `json:"enableServiceLinks"`
	PriorityClassName            string                `json:"priorityClassName"`
	RuntimeClassName             *string               `json:"runtimeClassName"`
	NodeSelector                 map[string]string     `json:"nodeSelector"`
	Tolerations                  []Toleration          `json:"tolerations"`
	Volumes                      []map[string]any      `json:"volumes"`
	Resources                    *ResourceRequirements `json:"resources"`
	Overhead                     map[string]string     `json:"overhead"`
	Containers                   []Container           `json:"containers"`
	InitContainers               []Container           `json:"initContainers"`
	EphemeralContainers          []Container           `json:"ephemeralContainers"`
	SecurityContext              *PodSecurityContext   `json:"securityContext"`
	Affinity                     map[string]any        `json:"affinity"`
}

// Toleration mirrors the Kubernetes type.
type Toleration struct {
	Key               string `json:"key"`
	Operator          string `json:"operator"`
	Value             string `json:"value"`
	Effect            string `json:"effect"`
	TolerationSeconds *int64 `json:"tolerationSeconds"`
}

// Container is the subset of a container the policy needs.
type Container struct {
	Name            string               `json:"name"`
	Image           string               `json:"image"`
	RestartPolicy   *string              `json:"restartPolicy"`
	Ports           []ContainerPort      `json:"ports"`
	Resources       ResourceRequirements `json:"resources"`
	SecurityContext *SecurityContext     `json:"securityContext"`
	VolumeDevices   []map[string]any     `json:"volumeDevices"`
	VolumeMounts    []VolumeMount        `json:"volumeMounts"`
	Command         []string             `json:"command"`
	Args            []string             `json:"args"`
	Env             []map[string]any     `json:"env"`
}

// VolumeMount identifies a container mount for read-only public-volume checks.
type VolumeMount struct {
	Name        string `json:"name"`
	MountPath   string `json:"mountPath"`
	ReadOnly    bool   `json:"readOnly"`
	SubPath     string `json:"subPath"`
	SubPathExpr string `json:"subPathExpr"`
}

// ContainerPort mirrors the Kubernetes type.
type ContainerPort struct {
	ContainerPort int    `json:"containerPort"`
	HostPort      int    `json:"hostPort"`
	HostIP        string `json:"hostIP"`
	Protocol      string `json:"protocol"`
}

type ResourceRequirements = accounting.Requirements

// SecurityContext is the subset of container securityContext the policy needs.
type SecurityContext struct {
	Privileged               *bool          `json:"privileged"`
	AllowPrivilegeEscalation *bool          `json:"allowPrivilegeEscalation"`
	ReadOnlyRootFilesystem   *bool          `json:"readOnlyRootFilesystem"`
	RunAsNonRoot             *bool          `json:"runAsNonRoot"`
	RunAsUser                *int64         `json:"runAsUser"`
	RunAsGroup               *int64         `json:"runAsGroup"`
	SupplementalGroups       []int64        `json:"supplementalGroups"`
	Capabilities             *Capabilities  `json:"capabilities"`
	SeccompProfile           *Seccomp       `json:"seccompProfile"`
	ProcMount                *string        `json:"procMount"`
	WindowsOptions           map[string]any `json:"windowsOptions"`
}

// Capabilities mirrors the Kubernetes type.
type Capabilities struct {
	Add  []string `json:"add"`
	Drop []string `json:"drop"`
}

// Seccomp is seccompProfile.
type Seccomp struct {
	Type string `json:"type"`
}

// PodSecurityContext is the subset of pod securityContext the policy needs.
type PodSecurityContext struct {
	RunAsNonRoot       *bool            `json:"runAsNonRoot"`
	RunAsUser          *int64           `json:"runAsUser"`
	RunAsGroup         *int64           `json:"runAsGroup"`
	SupplementalGroups []int64          `json:"supplementalGroups"`
	FSGroup            *int64           `json:"fsGroup"`
	SeccompProfile     *Seccomp         `json:"seccompProfile"`
	WindowsOptions     map[string]any   `json:"windowsOptions"`
	Sysctls            []map[string]any `json:"sysctls"`
}

// workloadKinds are the object kinds that embed a PodSpec and are admitted.
var workloadKinds = map[string]bool{
	"Pod": true, "Deployment": true, "ReplicaSet": true, "StatefulSet": true, "DaemonSet": true, "Job": true,
}

// Parse turns an admitted object into a Workload, following the pod template
// for controllers and the object itself for bare Pods.
func Parse(kind string, obj map[string]any) (*Workload, error) {
	if !workloadKinds[kind] {
		return nil, fmt.Errorf("unsupported kind %q", kind)
	}
	meta := mapOf(obj, "metadata")
	w := &Workload{
		Kind:        kind,
		Namespace:   str(meta["namespace"]),
		Name:        str(meta["name"]),
		Labels:      stringMap(meta["labels"]),
		Annotations: stringMap(meta["annotations"]),
		OwnerRefs:   ownerRefs(meta["ownerReferences"]),
	}
	if w.Name == "" {
		// generateName-only creates are rejected later; keep the prefix.
		w.Name = str(meta["generateName"])
	}

	spec := mapOf(obj, "spec")
	if kind == "Pod" {
		w.PodLabels = w.Labels
		if err := remarshal(spec, &w.PodSpec); err != nil {
			return nil, fmt.Errorf("decode pod spec: %w", err)
		}
		return w, nil
	}

	template := mapOf(spec, "template")
	w.PodLabels = stringMap(mapOf(template, "metadata")["labels"])
	if err := remarshal(mapOf(template, "spec"), &w.PodSpec); err != nil {
		return nil, fmt.Errorf("decode pod template: %w", err)
	}
	switch replicas := spec["replicas"].(type) {
	case float64:
		v := int(replicas)
		w.Replicas = &v
	case int:
		v := replicas
		w.Replicas = &v
	case int64:
		v := int(replicas)
		w.Replicas = &v
	}
	if kind == "Deployment" {
		strategy := mapOf(spec, "strategy")
		w.Strategy = str(strategy["type"])
		if rolling := mapOf(strategy, "rollingUpdate"); len(rolling) > 0 {
			if surge, ok := rolling["maxSurge"]; ok {
				s := fmt.Sprint(surge)
				w.MaxSurge = &s
			}
		}
	}
	return w, nil
}

// Totals and the admission allow-list must cover the same declared fields.
// Resource arithmetic itself is shared with inventory and pod observations.
func (w *Workload) Totals() (accounting.Totals, map[string]bool, error) {
	names := map[string]bool{}
	collect := func(r ResourceRequirements) {
		for k := range r.Requests {
			names[k] = true
		}
		for k := range r.Limits {
			names[k] = true
		}
	}
	project := func(containers []Container) []accounting.Container {
		rows := make([]accounting.Container, len(containers))
		for i, c := range containers {
			collect(c.Resources)
			rows[i] = accounting.Container{Name: c.Name, Resources: c.Resources}
			if c.RestartPolicy != nil {
				rows[i].RestartPolicy = *c.RestartPolicy
			}
		}
		return rows
	}
	pod := w.PodSpec
	if pod.Resources != nil {
		collect(*pod.Resources)
	}
	spec := accounting.Spec{
		Containers: project(pod.Containers), InitContainers: project(pod.InitContainers),
		Resources: pod.Resources, Overhead: pod.Overhead,
	}
	totals, err := spec.Effective(accounting.ResizeStatus{})
	return totals, names, err
}

// SortedResourceNames is used for stable denial messages.
func SortedResourceNames(names map[string]bool) []string {
	out := make([]string, 0, len(names))
	for k := range names {
		out = append(out, k)
	}
	sort.Strings(out)
	return out
}

func remarshal(from any, to any) error {
	raw, err := json.Marshal(from)
	if err != nil {
		return err
	}
	return json.Unmarshal(raw, to)
}

func mapOf(obj map[string]any, key string) map[string]any {
	if v, ok := obj[key].(map[string]any); ok {
		return v
	}
	return map[string]any{}
}

func str(v any) string {
	s, _ := v.(string)
	return s
}

func stringMap(v any) map[string]string {
	raw, ok := v.(map[string]any)
	if !ok {
		return nil
	}
	out := make(map[string]string, len(raw))
	for k, item := range raw {
		out[k] = str(item)
	}
	return out
}

func ownerRefs(v any) []OwnerRef {
	items, ok := v.([]any)
	if !ok {
		return nil
	}
	out := make([]OwnerRef, 0, len(items))
	for _, item := range items {
		m, ok := item.(map[string]any)
		if !ok {
			continue
		}
		ref := OwnerRef{
			APIVersion: str(m["apiVersion"]),
			Kind:       str(m["kind"]),
			Name:       str(m["name"]),
			UID:        str(m["uid"]),
		}
		if c, ok := m["controller"].(bool); ok {
			ref.Controller = &c
		}
		out = append(out, ref)
	}
	return out
}
