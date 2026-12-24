package main

import (
	"lab.internal/lab-resources/internal/hardware"

	"context"
	"crypto/tls"
	"crypto/x509"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"strconv"
	"time"
)

type kubeClient struct {
	base  string
	token string
	http  *http.Client
}

func newKubeClient(base, tokenFile, caFile string, timeout time.Duration) (*kubeClient, error) {
	token, err := os.ReadFile(tokenFile)
	if err != nil {
		return nil, fmt.Errorf("read service account token: %w", err)
	}
	tlsConfig := &tls.Config{MinVersion: tls.VersionTLS12}
	if caFile != "" {
		pem, err := os.ReadFile(caFile)
		if err != nil {
			return nil, fmt.Errorf("read CA: %w", err)
		}
		pool := x509.NewCertPool()
		if !pool.AppendCertsFromPEM(pem) {
			return nil, fmt.Errorf("invalid CA bundle")
		}
		tlsConfig.RootCAs = pool
	}
	return &kubeClient{base: base, token: string(token), http: &http.Client{
		Timeout:   timeout,
		Transport: &http.Transport{TLSClientConfig: tlsConfig},
		CheckRedirect: func(*http.Request, []*http.Request) error {
			return fmt.Errorf("kubernetes redirect refused")
		},
	}}, nil
}

func (k *kubeClient) get(ctx context.Context, path string, out any) error {
	request, err := http.NewRequestWithContext(ctx, http.MethodGet, k.base+path, nil)
	if err != nil {
		return err
	}
	request.Header.Set("Authorization", "Bearer "+k.token)
	request.Header.Set("Accept", "application/json")
	response, err := k.http.Do(request)
	if err != nil {
		return err
	}
	defer response.Body.Close()
	body, err := io.ReadAll(io.LimitReader(response.Body, (8<<20)+1))
	if err != nil {
		return err
	}
	if len(body) > 8<<20 {
		return fmt.Errorf("kubernetes response exceeds read limit")
	}
	if response.StatusCode != http.StatusOK {
		return fmt.Errorf("kubernetes %s: status %d", path, response.StatusCode)
	}
	return json.Unmarshal(body, out)
}

type objectMeta struct {
	Name              string            `json:"name"`
	Namespace         string            `json:"namespace"`
	UID               string            `json:"uid"`
	CreationTimestamp time.Time         `json:"creationTimestamp"`
	Labels            map[string]string `json:"labels"`
	DeletionTimestamp *time.Time        `json:"deletionTimestamp"`
}

type nodeList struct {
	Metadata struct {
		Continue string `json:"continue"`
	} `json:"metadata"`
	Items []struct {
		Metadata objectMeta `json:"metadata"`
		Spec     struct {
			Unschedulable bool `json:"unschedulable"`
		} `json:"spec"`
		Status struct {
			Capacity    map[string]string `json:"capacity"`
			Allocatable map[string]string `json:"allocatable"`
			Conditions  []struct {
				Type   string `json:"type"`
				Status string `json:"status"`
			} `json:"conditions"`
		} `json:"status"`
	} `json:"items"`
}

type pod struct {
	Metadata objectMeta `json:"metadata"`
	Spec     podSpec    `json:"spec"`
	Status   podStatus  `json:"status"`
}

type podSpec struct {
	NodeName       string            `json:"nodeName"`
	Containers     []container       `json:"containers"`
	InitContainers []container       `json:"initContainers"`
	Overhead       map[string]string `json:"overhead"`
	Resources      *resourceClaims   `json:"resources"`
}

type podStatus struct {
	Phase             string `json:"phase"`
	ContainerStatuses []struct {
		Resources *resourceClaims `json:"resources"`
	} `json:"containerStatuses"`
}

type podList struct {
	Metadata struct {
		Continue string `json:"continue"`
	} `json:"metadata"`
	Items []pod `json:"items"`
}

func (k *kubeClient) nodes(ctx context.Context) (nodeList, error) {
	var result nodeList
	token := ""
	for page := 0; page < 50; page++ {
		query := url.Values{"limit": {"500"}}
		if token != "" {
			query.Set("continue", token)
		}
		var list nodeList
		if err := k.get(ctx, "/api/v1/nodes?"+query.Encode(), &list); err != nil {
			return nodeList{}, err
		}
		if list.Items == nil {
			return nodeList{}, fmt.Errorf("node list has no items field")
		}
		if page == 0 {
			result = list
		} else {
			result.Items = append(result.Items, list.Items...)
		}
		next := list.Metadata.Continue
		if next == "" {
			if len(result.Items) > 500 {
				return nodeList{}, fmt.Errorf("node inventory exceeds limit")
			}
			result.Metadata.Continue = ""
			return result, nil
		}
		if next == token {
			return nodeList{}, fmt.Errorf("node pagination repeats its cursor")
		}
		token = next
	}
	return nodeList{}, fmt.Errorf("node pagination did not terminate")
}

func (k *kubeClient) pods(ctx context.Context) ([]pod, error) {
	var all []pod
	token := ""
	for page := 0; page < 50; page++ {
		query := url.Values{"limit": {"500"}}
		if token != "" {
			query.Set("continue", token)
		}
		var list podList
		if err := k.get(ctx, "/api/v1/pods?"+query.Encode(), &list); err != nil {
			return nil, err
		}
		if list.Items == nil {
			return nil, fmt.Errorf("pod list has no items field")
		}
		all = append(all, list.Items...)
		next := list.Metadata.Continue
		if next == "" {
			if len(all) > 20000 {
				return nil, fmt.Errorf("pod inventory exceeds limit")
			}
			return all, nil
		}
		if next == token {
			return nil, fmt.Errorf("pod pagination repeats its cursor")
		}
		token = next
	}
	return nil, fmt.Errorf("pod pagination did not terminate")
}

func (k *kubeClient) configmaps(ctx context.Context, namespace string) (configMapList, error) {
	var result configMapList
	token := ""
	for page := 0; page < 20; page++ {
		query := url.Values{"limit": {"200"}, "labelSelector": {"app=coder-node-telemetry"}}
		if token != "" {
			query.Set("continue", token)
		}
		var list configMapList
		if err := k.get(ctx, "/api/v1/namespaces/"+namespace+"/configmaps?"+query.Encode(), &list); err != nil {
			return configMapList{}, err
		}
		if list.Items == nil {
			return configMapList{}, fmt.Errorf("configmap list has no items field")
		}
		result.Items = append(result.Items, list.Items...)
		next := list.Metadata.Continue
		if next == "" {
			return result, nil
		}
		if next == token {
			return configMapList{}, fmt.Errorf("configmap pagination repeats its cursor")
		}
		token = next
	}
	return configMapList{}, fmt.Errorf("configmap pagination did not terminate")
}

type metricList struct {
	Items []struct {
		Metadata struct {
			Name string `json:"name"`
		} `json:"metadata"`
		Usage     map[string]string `json:"usage"`
		Timestamp time.Time         `json:"timestamp"`
	} `json:"items"`
}

type configMapList struct {
	Metadata struct {
		Continue string `json:"continue"`
	} `json:"metadata"`
	Items []struct {
		Metadata objectMeta        `json:"metadata"`
		Data     map[string]string `json:"data"`
	} `json:"items"`
}

type telemetrySample struct {
	ObservedAt    time.Time `json:"observedAt"`
	GPUAssignment *struct {
		ObservedAt string `json:"observed_at"`
		Status     string `json:"status"`
		Items      []struct {
			GPUUUID    string `json:"gpu_uuid"`
			Allocation string `json:"allocation"`
			Pod        *struct {
				Namespace string `json:"namespace"`
				Name      string `json:"name"`
				UID       string `json:"uid"`
				Container string `json:"container"`
			} `json:"pod"`
		} `json:"items"`
	} `json:"gpu_assignment"`
	GPUs []struct {
		Details     *hardware.Details `json:"details,omitempty"`
		Index       int               `json:"index"`
		UUID        string            `json:"uuid"`
		Model       string            `json:"model"`
		Utilization *int              `json:"utilization"`
		MemoryUsed  uint64            `json:"memoryUsedMiB"`
		MemoryTotal uint64            `json:"memoryTotalMiB"`
		Allocation  string            `json:"allocation"`
	} `json:"gpus"`
}

func parseInt(value string) (int64, bool) {
	parsed, err := strconv.ParseInt(value, 10, 64)
	return parsed, err == nil
}
