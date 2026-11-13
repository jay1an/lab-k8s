package main

import (
	"context"
	"encoding/csv"
	"encoding/json"
	"fmt"
	"log"
	"net"
	"net/http"
	"net/url"
	"os"
	"os/exec"
	"strconv"
	"strings"
	"syscall"
	"time"

	"github.com/coder/coder/v2/coderd/labcluster"
	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials/insecure"
	"k8s.io/client-go/rest"
	podresources "k8s.io/kubelet/pkg/apis/podresources/v1"
)

const socket = "/nodefs/kubelet.sock"

func main() {
	config, err := rest.InClusterConfig()
	if err != nil {
		log.Fatal(err)
	}
	config.Timeout = 5 * time.Second
	// Use the transport configured with the projected service-account token and CA.
	httpClient, err := rest.HTTPClientFor(config)
	if err != nil {
		log.Fatal(err)
	}
	httpClient.CheckRedirect = func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }
	name := os.Getenv("NODE_NAME")
	if name == "" {
		log.Fatal("NODE_NAME is required")
	}
	endpoint := config.Host + "/api/v1/namespaces/" + labcluster.TelemetryNamespace + "/configmaps/" + url.PathEscape(name)
	ticker := time.NewTicker(20 * time.Second)
	defer ticker.Stop()
	for {
		ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
		if err := report(ctx, httpClient, endpoint); err != nil {
			log.Printf("cannot publish node telemetry: %v", err)
		}
		cancel()
		<-ticker.C
	}
}

func report(ctx context.Context, client *http.Client, endpoint string) error {
	sample := labcluster.NodeTelemetry{ObservedAt: time.Now().UTC()}
	for _, spec := range []struct{ role, path, medium string }{
		{"System", "/nodefs", os.Getenv("SYSTEM_MEDIUM")},
		{"Data", "/datafs", os.Getenv("DATA_MEDIUM")},
	} {
		var fs syscall.Statfs_t
		if err := syscall.Statfs(spec.path, &fs); err != nil || fs.Bsize <= 0 || fs.Bfree > fs.Blocks || fs.Bavail > fs.Bfree {
			continue
		}
		block := uint64(fs.Bsize)
		sample.Disks = append(sample.Disks, labcluster.Disk{
			Role: spec.role, Medium: spec.medium, CapacityBytes: fs.Blocks * block,
			UsedBytes: (fs.Blocks - fs.Bfree) * block, AvailableBytes: fs.Bavail * block,
		})
	}
	if os.Getenv("GPU_ENABLED") == "1" {
		sample.GPUs = collectGPUs(ctx)
	}
	data, err := json.Marshal(sample)
	if err != nil {
		return err
	}
	patch, err := json.Marshal(map[string]any{"data": map[string]string{"sample": string(data)}})
	if err != nil {
		return err
	}
	request, err := http.NewRequestWithContext(ctx, http.MethodPatch, endpoint, strings.NewReader(string(patch)))
	if err != nil {
		return err
	}
	request.Header.Set("Content-Type", "application/merge-patch+json")
	response, err := client.Do(request)
	if err != nil {
		return err
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusOK {
		return fmt.Errorf("Kubernetes returned HTTP %d", response.StatusCode)
	}
	return nil
}

func collectGPUs(ctx context.Context) []labcluster.GPU {
	raw, err := exec.CommandContext(ctx, "nvidia-smi",
		"--query-gpu=index,uuid,name,utilization.gpu,memory.used,memory.total", "--format=csv,noheader,nounits").Output()
	if err != nil {
		return nil
	}
	rows, err := csv.NewReader(strings.NewReader(string(raw))).ReadAll()
	if err != nil || len(rows) > 64 {
		return nil
	}
	available, assigned := allocations(ctx)
	var result []labcluster.GPU
	for _, row := range rows {
		if len(row) != 6 {
			continue
		}
		for i := range row {
			row[i] = strings.TrimSpace(row[i])
		}
		index, indexErr := strconv.Atoi(row[0])
		util, utilErr := strconv.Atoi(row[3])
		used, usedErr := strconv.ParseUint(row[4], 10, 32)
		total, totalErr := strconv.ParseUint(row[5], 10, 32)
		if indexErr != nil || index < 0 || index >= 64 || usedErr != nil || totalErr != nil || total < used || total == 0 {
			continue
		}
		gpu := labcluster.GPU{Index: index, Model: row[2], MemoryUsed: used, MemoryTotal: total, Allocation: "Unknown"}
		if utilErr == nil && util >= 0 && util <= 100 {
			gpu.Utilization = &util
		}
		if assigned[row[1]] {
			gpu.Allocation = "Allocated"
		} else if available[row[1]] {
			gpu.Allocation = "Unallocated"
		}
		result = append(result, gpu)
	}
	return result
}

func allocations(ctx context.Context) (map[string]bool, map[string]bool) {
	ctx, cancel := context.WithTimeout(ctx, 3*time.Second)
	defer cancel()
	conn, err := grpc.NewClient("passthrough:///kubelet",
		grpc.WithTransportCredentials(insecure.NewCredentials()),
		grpc.WithContextDialer(func(ctx context.Context, _ string) (net.Conn, error) {
			return (&net.Dialer{}).DialContext(ctx, "unix", socket)
		}))
	if err != nil {
		return nil, nil
	}
	defer conn.Close()
	client := podresources.NewPodResourcesListerClient(conn)
	allocated, err := client.List(ctx, &podresources.ListPodResourcesRequest{})
	if err != nil {
		return nil, nil
	}
	assigned := make(map[string]bool)
	remember := func(devices []*podresources.ContainerDevices, ids map[string]bool) {
		for _, device := range devices {
			if device.GetResourceName() == "nvidia.com/gpu" {
				for _, id := range device.GetDeviceIds() {
					ids[id] = true
				}
			}
		}
	}
	for _, pod := range allocated.GetPodResources() {
		for _, container := range pod.GetContainers() {
			remember(container.GetDevices(), assigned)
		}
	}
	inventory, err := client.GetAllocatableResources(ctx, &podresources.AllocatableResourcesRequest{})
	if err != nil {
		return nil, assigned
	}
	available := make(map[string]bool)
	remember(inventory.GetDevices(), available)
	return available, assigned
}
