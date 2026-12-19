package admission

import (
	"encoding/json"
	"errors"
	"fmt"
	"sort"
)

// errFractionalGPU marks a GPU quantity that is not a whole card.
var errFractionalGPU = errors.New("GPUs are allocated as whole cards only")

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
	NodeName                     string              `json:"nodeName"`
	RestartPolicy                string              `json:"restartPolicy"`
	ImagePullSecrets             []map[string]any    `json:"imagePullSecrets"`
	HostNetwork                  bool                `json:"hostNetwork"`
	HostPID                      bool                `json:"hostPID"`
	HostIPC                      bool                `json:"hostIPC"`
	ShareProcessNamespace        *bool               `json:"shareProcessNamespace"`
	AutomountServiceAccountToken *bool               `json:"automountServiceAccountToken"`
	ServiceAccountName           string              `json:"serviceAccountName"`
	EnableServiceLinks           *bool               `json:"enableServiceLinks"`
	PriorityClassName            string              `json:"priorityClassName"`
	RuntimeClassName             *string             `json:"runtimeClassName"`
	NodeSelector                 map[string]string   `json:"nodeSelector"`
	Tolerations                  []Toleration        `json:"tolerations"`
	Volumes                      []map[string]any    `json:"volumes"`
	Containers                   []Container         `json:"containers"`
	InitContainers               []Container         `json:"initContainers"`
	EphemeralContainers          []Container         `json:"ephemeralContainers"`
	SecurityContext              *PodSecurityContext `json:"securityContext"`
	Affinity                     map[string]any      `json:"affinity"`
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

// ResourceRequirements keeps quantities as strings; parsing is explicit so a
// malformed quantity is a deny, not a silent zero.
type ResourceRequirements struct {
	Requests map[string]string `json:"requests"`
	Limits   map[string]string `json:"limits"`
}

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

// ResourceTotals is the effective request/limit of a workload.
//
// Kubernetes counts init containers separately from app containers: for each
// resource the effective value is max(sum(containers), max(init containers)).
// Native sidecars (initContainers with restartPolicy: Always) are the
// exception: they keep running next to the app containers, so their resources
// add to the app-container sum instead of competing with the init maximum.
// Getting either case wrong lets a small app container smuggle a large sidecar
// or init container past a naive budget check.
type ResourceTotals struct {
	RequestMilliCPU int64
	RequestMemory   int64
	LimitMilliCPU   int64
	LimitMemory     int64
	LimitGPU        int64
	// NonIntegerGPU is set when a fractional GPU request is present.
	NonIntegerGPU bool
}

// Totals computes the effective resources and the union of resource names used.
func (w *Workload) Totals() (ResourceTotals, map[string]bool, error) {
	var out ResourceTotals
	names := map[string]bool{}

	sumContainers := ResourceTotals{}
	initMax := ResourceTotals{}
	for i, c := range w.PodSpec.Containers {
		if err := accumulate(&sumContainers, c, names); err != nil {
			return out, nil, fmt.Errorf("container[%d] %q: %w", i, c.Name, err)
		}
	}
	for i, c := range w.PodSpec.InitContainers {
		if isNativeSidecar(c) {
			if err := accumulate(&sumContainers, c, names); err != nil {
				return out, nil, fmt.Errorf("sidecar[%d] %q: %w", i, c.Name, err)
			}
			continue
		}
		one := ResourceTotals{}
		if err := accumulate(&one, c, names); err != nil {
			return out, nil, fmt.Errorf("initContainer[%d] %q: %w", i, c.Name, err)
		}
		initMax.RequestMilliCPU = max64(initMax.RequestMilliCPU, one.RequestMilliCPU)
		initMax.RequestMemory = max64(initMax.RequestMemory, one.RequestMemory)
		initMax.LimitMilliCPU = max64(initMax.LimitMilliCPU, one.LimitMilliCPU)
		initMax.LimitMemory = max64(initMax.LimitMemory, one.LimitMemory)
		initMax.LimitGPU = max64(initMax.LimitGPU, one.LimitGPU)
	}
	out.RequestMilliCPU = max64(sumContainers.RequestMilliCPU, initMax.RequestMilliCPU)
	out.RequestMemory = max64(sumContainers.RequestMemory, initMax.RequestMemory)
	out.LimitMilliCPU = max64(sumContainers.LimitMilliCPU, initMax.LimitMilliCPU)
	out.LimitMemory = max64(sumContainers.LimitMemory, initMax.LimitMemory)
	out.LimitGPU = max64(sumContainers.LimitGPU, initMax.LimitGPU)
	if out.LimitGPU < 0 {
		out.NonIntegerGPU = true
	}
	return out, names, nil
}

// isNativeSidecar reports whether an init container keeps running for the
// lifetime of the pod.
func isNativeSidecar(c Container) bool {
	return c.RestartPolicy != nil && *c.RestartPolicy == "Always"
}

// GPUCount is the admitted number of whole GPUs.
func (t ResourceTotals) GPUCount() int { return int(t.LimitGPU) }

func accumulate(dst *ResourceTotals, c Container, names map[string]bool) error {
	for name := range c.Resources.Requests {
		names[name] = true
	}
	for name := range c.Resources.Limits {
		names[name] = true
	}
	cpuReq, err := cpuMillis(c.Resources.Requests["cpu"])
	if err != nil {
		return err
	}
	memReq, err := memoryBytes(c.Resources.Requests["memory"])
	if err != nil {
		return err
	}
	cpuLim, err := cpuMillis(c.Resources.Limits["cpu"])
	if err != nil {
		return err
	}
	memLim, err := memoryBytes(c.Resources.Limits["memory"])
	if err != nil {
		return err
	}
	gpuLim := int64(0)
	if q, ok := c.Resources.Limits[gpuResource]; ok && q != "" {
		v, err := parseWholeGPU(q)
		if err != nil {
			return errFractionalGPU
		}
		gpuLim = int64(v)
	}
	dst.RequestMilliCPU += cpuReq
	dst.RequestMemory += memReq
	dst.LimitMilliCPU += cpuLim
	dst.LimitMemory += memLim
	dst.LimitGPU += gpuLim
	return nil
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

func max64(a, b int64) int64 {
	if a > b {
		return a
	}
	return b
}
