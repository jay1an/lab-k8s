// Package decision is the client for the W2 policy/entitlement backend.
//
// The OpenAPI and internal contract are not frozen yet. This package defines
// the minimum request/response shape the webhook needs and keeps it behind an
// interface, so the transport can be replaced without touching admission
// logic. Everything here is read-only: admission never reserves, deducts or
// mutates policy state.
package decision

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"strings"
	"time"
)

// Business error codes shared with CONTRACT.md. They are transport values, not
// user-facing strings.
const (
	CodeAccessDenied      = "ACCESS_DENIED"
	CodeApprovalRequired  = "APPROVAL_REQUIRED"
	CodeQuotaExceeded     = "QUOTA_EXCEEDED"
	CodeHomeNotReady      = "HOME_NOT_READY"
	CodeGrantExpired      = "GRANT_EXPIRED"
	CodeStorageUnavail    = "STORAGE_UNAVAILABLE"
	CodeNoCapacity        = "NO_CAPACITY"
	CodePolicyUnavailable = "POLICY_UNAVAILABLE"
	CodeSecurityRule      = "SECURITY_RULE"
)

// Subject is the trusted identity derived from the namespace, never from the
// workload object.
type Subject struct {
	UserID      string `json:"user_id"`
	Namespace   string `json:"namespace"`
	WorkspaceID string `json:"workspace_id,omitempty"`
}

// Request is the resource shape admission extracted from the workload.
type Request struct {
	UID              string            `json:"uid"`
	Operation        string            `json:"operation"`
	Kind             string            `json:"kind"`
	Name             string            `json:"name"`
	Pool             string            `json:"pool"`
	CPU              int64             `json:"cpu_millicores"`
	Memory           int64             `json:"memory_bytes"`
	EphemeralStorage int64             `json:"ephemeral_storage_bytes"`
	GPU              int               `json:"gpu_count"`
	GPUModel         string            `json:"gpu_model,omitempty"`
	Containers       int               `json:"containers"`
	InitContainers   int               `json:"init_containers"`
	PodLabels        map[string]string `json:"pod_labels,omitempty"`
}

// Constraints narrows what the admitted object may reference. An empty list
// means "no additional constraint from the backend"; the static rules still
// apply.
type Constraints struct {
	VolumeClaims    []string `json:"volume_claims,omitempty"`
	StorageClasses  []string `json:"storage_classes,omitempty"`
	GPUModels       []string `json:"gpu_models,omitempty"`
	Pools           []string `json:"pools,omitempty"`
	MaxCPU          int64    `json:"max_cpu_millicores,omitempty"`
	MaxMemory       int64    `json:"max_memory_bytes,omitempty"`
	MaxGPU          int      `json:"max_gpu,omitempty"`
	ScratchMaxBytes int64    `json:"scratch_max_bytes,omitempty"`
}

// Decision is the backend verdict.
type Decision struct {
	Allow       bool        `json:"allow"`
	Code        string      `json:"code,omitempty"`
	Reason      string      `json:"reason,omitempty"`
	DecisionID  string      `json:"decision_id,omitempty"`
	Constraints Constraints `json:"constraints,omitempty"`
}

func (d Decision) Deny() bool { return !d.Allow }

// Provider resolves a decision. Implementations must be safe for concurrent use.
type Provider interface {
	Decide(ctx context.Context, subject Subject, request Request) (Decision, error)
	Name() string
}

// HTTPProvider calls the W2 internal admission endpoint.
type HTTPProvider struct {
	BaseURL string
	Token   string
	Client  *http.Client
}

func (p HTTPProvider) Name() string { return "http:" + p.BaseURL }

func (p HTTPProvider) Decide(ctx context.Context, subject Subject, request Request) (Decision, error) {
	payload := struct {
		APIVersion string  `json:"api_version"`
		Kind       string  `json:"kind"`
		Subject    Subject `json:"subject"`
		Request    Request `json:"request"`
	}{
		APIVersion: "lab.internal/v1",
		Kind:       "AdmissionDecisionRequest",
		Subject:    subject,
		Request:    request,
	}
	body, err := json.Marshal(payload)
	if err != nil {
		return Decision{}, fmt.Errorf("encode decision request: %w", err)
	}
	client := p.Client
	if client == nil {
		client = &http.Client{Timeout: 2 * time.Second}
	}
	url := strings.TrimSuffix(p.BaseURL, "/") + "/internal/v1/admission/decide"
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, url, bytes.NewReader(body))
	if err != nil {
		return Decision{}, err
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Accept", "application/json")
	if p.Token != "" {
		req.Header.Set("Authorization", "Bearer "+p.Token)
	}
	resp, err := client.Do(req)
	if err != nil {
		return Decision{}, fmt.Errorf("policy backend: %w", err)
	}
	defer resp.Body.Close()
	raw, err := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	if err != nil {
		return Decision{}, fmt.Errorf("policy backend: read body: %w", err)
	}
	if resp.StatusCode != http.StatusOK {
		return Decision{}, fmt.Errorf("policy backend: %s", resp.Status)
	}
	dec := Decision{}
	if err := json.Unmarshal(raw, &dec); err != nil {
		return Decision{}, fmt.Errorf("policy backend: decode decision: %w", err)
	}
	if dec.Allow && dec.Code != "" {
		return Decision{}, fmt.Errorf("policy backend: allow decision carries deny code %q", dec.Code)
	}
	if !dec.Allow && dec.Code == "" {
		return Decision{}, fmt.Errorf("policy backend: deny decision without a code")
	}
	return dec, nil
}

// StaticProvider returns one fixed verdict. It is only for local tests and
// isolated dry runs; it must be marked as such wherever it is selected.
type StaticProvider struct {
	Verdict Decision
}

func (s StaticProvider) Name() string { return "static-fixture" }

func (s StaticProvider) Decide(context.Context, Subject, Request) (Decision, error) {
	return s.Verdict, nil
}
