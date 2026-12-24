// GPU telemetry collector for lab-resources.
//
// Runs one pod per compute node with RuntimeClass nvidia, which injects the
// device nodes, driver libraries and nvidia-smi (no hostPath, no privileged
// mode, no host control sockets, no GPU allocation) and
// publishes the existing coder-node-telemetry ConfigMap sample shape.
package main

import (
	"bytes"
	"context"
	"crypto/tls"
	"crypto/x509"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/exec"
	"strconv"
	"strings"
	"time"

	"lab.internal/lab-resources/internal/hardware"
)

type gpu struct {
	Details     *hardware.Details `json:"details,omitempty"`
	Index       int               `json:"index"`
	UUID        string            `json:"uuid"`
	Model       string            `json:"model"`
	Utilization *int              `json:"utilization"`
	MemoryUsed  uint64            `json:"memoryUsedMiB"`
	MemoryTotal uint64            `json:"memoryTotalMiB"`
	Allocation  string            `json:"allocation"`
}

type sample struct {
	ObservedAt    time.Time      `json:"observedAt"`
	GPUs          []gpu          `json:"gpus"`
	GPUAssignment *gpuAssignment `json:"gpu_assignment,omitempty"`
}

type config struct {
	node      string
	namespace string
	smi       string
	api       string
	tokenFile string
	caFile    string
	socket    string
	interval  time.Duration
}

func loadConfig() (config, error) {
	c := config{
		node:      os.Getenv("NODE_NAME"),
		namespace: envOr("TELEMETRY_NAMESPACE", "lab-resources"),
		smi:       envOr("NVIDIA_SMI", "/usr/bin/nvidia-smi"),
		api:       envOr("KUBERNETES_API", "https://kubernetes.default.svc"),
		tokenFile: envOr("KUBERNETES_TOKEN_FILE", "/var/run/secrets/kubernetes.io/serviceaccount/token"),
		caFile:    envOr("KUBERNETES_CA_FILE", "/var/run/secrets/kubernetes.io/serviceaccount/ca.crt"),
		socket:    envOr("PODRESOURCES_SOCKET", podResourcesSocket),
	}
	if c.node == "" || len(c.node) > 253 {
		return c, fmt.Errorf("NODE_NAME is required")
	}
	seconds, err := strconv.Atoi(envOr("INTERVAL_SECONDS", "30"))
	if err != nil || seconds < 10 || seconds > 3600 {
		return c, fmt.Errorf("INTERVAL_SECONDS out of range")
	}
	c.interval = time.Duration(seconds) * time.Second
	return c, nil
}

func envOr(key, fallback string) string {
	if v := strings.TrimSpace(os.Getenv(key)); v != "" {
		return v
	}
	return fallback
}

// parseSMI parses `nvidia-smi --query-gpu=index,uuid,name,memory.total,memory.used,utilization.gpu --format=csv,noheader,nounits`.
func parseSMI(output string, now time.Time) (sample, error) {
	result := sample{ObservedAt: now.UTC()}
	seen := map[int]bool{}
	for _, line := range strings.Split(output, "\n") {
		line = strings.TrimSpace(line)
		if line == "" {
			continue
		}
		parts := strings.Split(line, ",")
		if len(parts) != 6 && len(parts) != 11 {
			return sample{}, fmt.Errorf("unexpected nvidia-smi row")
		}
		for i := range parts {
			parts[i] = strings.TrimSpace(parts[i])
		}
		index, err := strconv.Atoi(parts[0])
		if err != nil || index < 0 || index > 63 || seen[index] {
			return sample{}, fmt.Errorf("invalid or duplicate GPU index")
		}
		seen[index] = true
		total, err := strconv.ParseUint(parts[3], 10, 64)
		if err != nil || total == 0 || total > 1<<20 {
			return sample{}, fmt.Errorf("invalid GPU memory total")
		}
		used, err := strconv.ParseUint(parts[4], 10, 64)
		if err != nil || used > total {
			return sample{}, fmt.Errorf("invalid GPU memory used")
		}
		util, err := strconv.Atoi(parts[5])
		if err != nil || util < 0 || util > 100 {
			return sample{}, fmt.Errorf("invalid GPU utilization")
		}
		model, uuid := parts[2], parts[1]
		if model == "" || uuid == "" || len(model) > 200 || len(uuid) > 200 {
			return sample{}, fmt.Errorf("missing GPU model or identifier")
		}
		value := util
		var details *hardware.Details
		if len(parts) == 11 {
			details = (&hardware.Details{Driver: parts[6], Compute: parts[7], Temperature: hardware.Reading(parts[8], 150), Power: hardware.Reading(parts[9], 5000), PowerLimit: hardware.Reading(parts[10], 5000)}).Clean()
		}
		result.GPUs = append(result.GPUs, gpu{Details: details, Index: index, UUID: uuid, Model: model,
			Utilization: &value, MemoryUsed: used, MemoryTotal: total, Allocation: "unknown"})
	}
	if len(result.GPUs) == 0 || len(result.GPUs) > 64 {
		return sample{}, fmt.Errorf("no usable GPU rows")
	}
	return result, nil
}

func readSMI(path string, driver *driverInfo) (sample, error) {
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	const base = "--query-gpu=index,uuid,name,memory.total,memory.used,utilization.gpu"
	const extra = ",driver_version,compute_cap,temperature.gpu,power.draw,power.limit"
	const csv = "--format=csv,noheader,nounits"
	out, err := exec.CommandContext(ctx, path, base+extra, csv).Output()
	if err != nil && ctx.Err() == nil {
		// Older drivers can reject optional query fields.
		out, err = exec.CommandContext(ctx, path, base, csv).Output()
	}
	if err != nil {
		return sample{}, fmt.Errorf("nvidia-smi failed: %w", err)
	}
	doc, err := parseSMI(string(out), time.Now())
	if err == nil {
		driver.attach(ctx, path, &doc)
	}
	return doc, err
}

type client struct {
	base, token string
	http        *http.Client
}

func newClient(c config) (*client, error) {
	token, err := os.ReadFile(c.tokenFile)
	if err != nil {
		return nil, err
	}
	pool := x509.NewCertPool()
	if pem, err := os.ReadFile(c.caFile); err == nil {
		pool.AppendCertsFromPEM(pem)
	}
	return &client{base: c.api, token: strings.TrimSpace(string(token)),
		http: &http.Client{Timeout: 15 * time.Second,
			Transport: &http.Transport{TLSClientConfig: &tls.Config{RootCAs: pool, MinVersion: tls.VersionTLS12}}}}, nil
}

func (c *client) request(ctx context.Context, method, path string, body []byte) ([]byte, int, error) {
	req, err := http.NewRequestWithContext(ctx, method, c.base+path, bytes.NewReader(body))
	if err != nil {
		return nil, 0, err
	}
	req.Header.Set("Authorization", "Bearer "+c.token)
	req.Header.Set("Content-Type", "application/json")
	resp, err := c.http.Do(req)
	if err != nil {
		return nil, 0, err
	}
	defer resp.Body.Close()
	data, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	return data, resp.StatusCode, nil
}

func (c *client) existingVersion(ctx context.Context, namespace, name string) (string, bool) {
	body, status, err := c.request(ctx, http.MethodGet,
		"/api/v1/namespaces/"+namespace+"/configmaps/"+name, nil)
	if err != nil || status != http.StatusOK {
		return "", false
	}
	var object struct {
		Metadata struct {
			ResourceVersion string `json:"resourceVersion"`
		} `json:"metadata"`
	}
	if json.Unmarshal(body, &object) != nil {
		return "", false
	}
	return object.Metadata.ResourceVersion, object.Metadata.ResourceVersion != ""
}

func (c *client) publish(ctx context.Context, namespace, name string, doc sample) error {
	name = strings.ToLower(name)
	payload, err := json.Marshal(doc)
	if err != nil {
		return err
	}
	base := "/api/v1/namespaces/" + namespace + "/configmaps"
	metadata := map[string]any{"name": name, "namespace": namespace,
		"labels": map[string]string{"app": "coder-node-telemetry"}}
	object := map[string]any{"apiVersion": "v1", "kind": "ConfigMap",
		"metadata": metadata, "data": map[string]string{"sample": string(payload)}}
	body, _ := json.Marshal(object)
	_, status, err := c.request(ctx, http.MethodPost, base, body)
	if err == nil && status == http.StatusCreated {
		return nil
	}
	if err != nil || status != http.StatusConflict {
		return fmt.Errorf("create configmap: status %d: %v", status, err)
	}
	// Lost a creation race or the object already exists: update with the
	// current resourceVersion, never a version on the create request.
	version, ok := c.existingVersion(ctx, namespace, name)
	if !ok {
		return fmt.Errorf("existing configmap has no resourceVersion")
	}
	metadata["resourceVersion"] = version
	body, _ = json.Marshal(object)
	_, status, err = c.request(ctx, http.MethodPut, base+"/"+name, body)
	if err != nil || (status != http.StatusOK && status != http.StatusCreated) {
		return fmt.Errorf("update configmap: status %d: %v", status, err)
	}
	return nil
}

func main() {
	cfg, err := loadConfig()
	if err != nil {
		panic(err)
	}
	api, err := newClient(cfg)
	if err != nil {
		panic(err)
	}
	var driver driverInfo
	previous := map[string]string{}
	for {
		ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
		doc, err := readSMI(cfg.smi, &driver)
		if err == nil {
			snapshot := readPodResources(ctx, cfg.socket)
			snapshot.SampleAt = doc.ObservedAt
			identities := api.identities(ctx, snapshot)
			assignment := buildAssignment(doc.GPUs, snapshot, identities, previous,
				time.Now(), 2*cfg.interval, cfg.node)
			doc.GPUAssignment = &assignment
			next := map[string]string{}
			for _, item := range assignment.Items {
				if item.Allocation == "allocated" && item.Pod != nil {
					if identity, ok := identities[item.Pod.Namespace+"/"+item.Pod.Name]; ok && identity.Valid {
						next[item.GPUUUID] = identity.UID
					}
				}
			}
			for i := range doc.GPUs {
				for _, item := range assignment.Items {
					if item.GPUUUID == doc.GPUs[i].UUID {
						doc.GPUs[i].Allocation = item.Allocation
					}
				}
			}
			previous = next
			err = api.publish(ctx, cfg.namespace, cfg.node, doc)
		}
		cancel()
		if err != nil {
			fmt.Fprintln(os.Stderr, "collector:", err)
		}
		time.Sleep(cfg.interval)
	}
}
