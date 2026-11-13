// Package labcluster exposes a filtered snapshot for the authenticated Coder dashboard.
package labcluster

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"sort"
	"sync"
	"time"

	"k8s.io/apimachinery/pkg/api/resource"
	"k8s.io/client-go/rest"
)

const (
	inventoryPath = "/api/v1/nodes?limit=200"
	usagePath     = "/apis/metrics.k8s.io/v1beta1/nodes"
	snapshotTTL   = 15 * time.Second
	maxSampleAge  = 90 * time.Second
	maxResponse   = 4 << 20
)

type Snapshot struct {
	ObservedAt time.Time `json:"observedAt"`
	Nodes      []Node    `json:"nodes"`
}

type Node struct {
	Name         string         `json:"name"`
	Role         string         `json:"role"`
	Ready        string         `json:"ready"`
	Cordoned     bool           `json:"cordoned"`
	CPUCapacity  int64          `json:"cpuCapacityMillis"`
	CPUAlloc     int64          `json:"cpuAllocatableMillis"`
	RAMCapacity  int64          `json:"ramCapacityBytes"`
	RAMAlloc     int64          `json:"ramAllocatableBytes"`
	GPUModel     string         `json:"gpuModel,omitempty"`
	GPUCount     int64          `json:"gpuCount"`
	GPUAlloc     int64          `json:"gpuAllocatable"`
	Usage        *Usage         `json:"usage,omitempty"`
	Allocated    *Resources     `json:"allocated,omitempty"`
	ScratchAlloc int64          `json:"scratchAllocatableBytes"`
	Telemetry    *NodeTelemetry `json:"telemetry,omitempty"`
}

type Usage struct {
	ObservedAt time.Time `json:"observedAt"`
	CPUMillis  int64     `json:"cpuMillis"`
	RAMBytes   int64     `json:"ramBytes"`
}

type nodeMetadata struct {
	Name      string            `json:"name"`
	Labels    map[string]string `json:"labels"`
	CreatedAt time.Time         `json:"creationTimestamp"`
}

type inventoryNode struct {
	Metadata nodeMetadata `json:"metadata"`
	Spec     struct {
		Unschedulable bool `json:"unschedulable"`
	} `json:"spec"`
	Status struct {
		Capacity    map[string]resource.Quantity `json:"capacity"`
		Allocatable map[string]resource.Quantity `json:"allocatable"`
		Conditions  []struct {
			Type   string `json:"type"`
			Status string `json:"status"`
		} `json:"conditions"`
	} `json:"status"`
}

type nodeMetrics struct {
	Metadata  nodeMetadata                 `json:"metadata"`
	Timestamp time.Time                    `json:"timestamp"`
	Usage     map[string]resource.Quantity `json:"usage"`
}

type kubeList[T any] struct {
	Metadata struct {
		Continue string `json:"continue"`
	} `json:"metadata"`
	Items []T `json:"items"`
}

type Reader struct {
	client       *http.Client
	host         string
	gpuModelKey  string
	computeLabel string
	mu           sync.Mutex
	cached       Snapshot
}

func InCluster(gpuModelKey, computeLabel string) (*Reader, error) {
	config, err := rest.InClusterConfig()
	if err != nil {
		return nil, err
	}
	config.Timeout = 3 * time.Second
	config.Proxy = func(*http.Request) (*url.URL, error) {
		return nil, nil
	}
	client, err := rest.HTTPClientFor(config)
	if err != nil {
		return nil, err
	}
	client.CheckRedirect = func(*http.Request, []*http.Request) error {
		return http.ErrUseLastResponse
	}
	if gpuModelKey == "" {
		gpuModelKey = "nvidia.com/gpu.product"
	}
	return &Reader{
		client: client, host: config.Host, gpuModelKey: gpuModelKey, computeLabel: computeLabel,
	}, nil
}

func (reader *Reader) read(ctx context.Context, path string) ([]byte, error) {
	request, err := http.NewRequestWithContext(ctx, http.MethodGet, reader.host+path, nil)
	if err != nil {
		return nil, err
	}
	request.Header.Set("Accept", "application/json")
	response, err := reader.client.Do(request)
	if err != nil {
		return nil, err
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("Kubernetes returned HTTP %d", response.StatusCode)
	}
	body, err := io.ReadAll(io.LimitReader(response.Body, maxResponse+1))
	if err != nil || len(body) > maxResponse {
		return nil, fmt.Errorf("cannot read bounded Kubernetes response")
	}
	return body, nil
}

func fetch[T any](ctx context.Context, reader *Reader, path string) ([]T, error) {
	body, err := reader.read(ctx, path)
	if err != nil {
		return nil, err
	}
	var list kubeList[T]
	if err := json.Unmarshal(body, &list); err != nil {
		return nil, err
	}
	if list.Metadata.Continue != "" || len(list.Items) > 200 || list.Items == nil {
		return nil, fmt.Errorf("incomplete Kubernetes snapshot")
	}
	return list.Items, nil
}

func (r *Reader) Snapshot(ctx context.Context) (Snapshot, error) {
	r.mu.Lock()
	defer r.mu.Unlock()
	if time.Since(r.cached.ObservedAt) < snapshotTTL {
		return withoutExpiredUsage(r.cached, time.Now()), nil
	}
	ctx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	inventory, err := fetch[inventoryNode](ctx, r, inventoryPath)
	if err != nil {
		r.cached = Snapshot{}
		return Snapshot{}, err
	}
	var metrics []nodeMetrics
	var allocations map[string]Resources
	var telemetry map[string]NodeTelemetry
	var sources sync.WaitGroup
	sources.Go(func() { metrics, _ = fetch[nodeMetrics](ctx, r, usagePath) })
	sources.Go(func() { allocations, _ = r.allocations(ctx) })
	sources.Go(func() { telemetry = r.telemetry(ctx) })
	sources.Wait()
	now := time.Now().UTC()
	result := Snapshot{ObservedAt: now, Nodes: make([]Node, 0, len(inventory))}
	byName := make(map[string]*nodeMetrics, len(metrics))
	for i := range metrics {
		name := metrics[i].Metadata.Name
		if _, exists := byName[name]; exists {
			byName[name] = nil
		} else {
			byName[name] = &metrics[i]
		}
	}
	seen := make(map[string]bool, len(inventory))
	for _, entry := range inventory {
		node, err := r.project(entry, byName[entry.Metadata.Name], now)
		if err != nil || seen[entry.Metadata.Name] {
			r.cached = Snapshot{}
			return Snapshot{}, fmt.Errorf("invalid node inventory")
		}
		seen[entry.Metadata.Name] = true
		if allocations != nil {
			allocation := allocations[node.Name]
			node.Allocated = &allocation
		}
		if sample, ok := telemetry[node.Name]; ok && fresh(sample.ObservedAt, entry.Metadata.CreatedAt, now) {
			node.Telemetry = &sample
		}
		result.Nodes = append(result.Nodes, node)
	}
	sort.Slice(result.Nodes, func(i, j int) bool { return result.Nodes[i].Name < result.Nodes[j].Name })
	r.cached = result
	return result, nil
}

func withoutExpiredUsage(snapshot Snapshot, now time.Time) Snapshot {
	snapshot.Nodes = append([]Node{}, snapshot.Nodes...)
	for i := range snapshot.Nodes {
		usage := snapshot.Nodes[i].Usage
		if usage != nil && now.Sub(usage.ObservedAt) > maxSampleAge {
			snapshot.Nodes[i].Usage = nil
		}
		if telemetry := snapshot.Nodes[i].Telemetry; telemetry != nil && now.Sub(telemetry.ObservedAt) > maxSampleAge {
			snapshot.Nodes[i].Telemetry = nil
		}
	}
	return snapshot
}

func (r *Reader) project(entry inventoryNode, metrics *nodeMetrics, now time.Time) (Node, error) {
	const gpu = "nvidia.com/gpu"
	node := Node{Name: entry.Metadata.Name, Ready: "Unknown", Role: "Other", Cordoned: entry.Spec.Unschedulable}
	if node.Name == "" {
		return Node{}, fmt.Errorf("missing node name")
	}
	labels := entry.Metadata.Labels
	if labels[r.computeLabel] == "compute" {
		node.Role = "Compute"
	}
	for _, key := range []string{"node-role.kubernetes.io/control-plane", "node-role.kubernetes.io/master"} {
		if _, exists := labels[key]; exists {
			node.Role = "Control plane"
		}
	}
	for _, condition := range entry.Status.Conditions {
		if condition.Type == "Ready" && (condition.Status == "True" || condition.Status == "False") {
			node.Ready = condition.Status
		}
	}
	for _, value := range []struct {
		fields map[string]resource.Quantity
		name   string
		milli  bool
		out    *int64
	}{
		{entry.Status.Capacity, "cpu", true, &node.CPUCapacity},
		{entry.Status.Capacity, "memory", false, &node.RAMCapacity},
		{entry.Status.Allocatable, "cpu", true, &node.CPUAlloc},
		{entry.Status.Allocatable, "memory", false, &node.RAMAlloc},
	} {
		var ok bool
		*value.out, ok = quantity(value.fields, value.name, value.milli)
		if !ok {
			return Node{}, fmt.Errorf("invalid node resource")
		}
	}
	node.GPUAlloc, _ = quantity(entry.Status.Allocatable, gpu, false)
	node.GPUCount, _ = quantity(entry.Status.Capacity, gpu, false)
	node.ScratchAlloc, _ = quantity(entry.Status.Allocatable, "ephemeral-storage", false)
	if node.GPUCount > 0 {
		node.GPUModel = labels[r.gpuModelKey]
	}
	if metrics != nil && !metrics.Timestamp.Before(entry.Metadata.CreatedAt) &&
		!metrics.Timestamp.Before(now.Add(-maxSampleAge)) && !metrics.Timestamp.After(now.Add(5*time.Second)) {
		cpu, cpuOK := quantity(metrics.Usage, "cpu", true)
		ram, ramOK := quantity(metrics.Usage, "memory", false)
		if cpuOK && ramOK {
			node.Usage = &Usage{ObservedAt: metrics.Timestamp, CPUMillis: cpu, RAMBytes: ram}
		}
	}
	return node, nil
}

func quantity(fields map[string]resource.Quantity, key string, milli bool) (int64, bool) {
	value, ok := fields[key]
	limit := int64(9_007_199_254_740_991)
	if milli {
		limit /= 1000
	}
	if !ok || value.Sign() < 0 || value.CmpInt64(limit) > 0 {
		return 0, false
	}
	if milli {
		return value.MilliValue(), true
	}
	return value.Value(), true
}
