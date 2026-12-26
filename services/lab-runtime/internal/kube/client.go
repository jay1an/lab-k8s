// Package kube is a deliberately small Kubernetes REST client.
//
// The worker build environment has no network access and no module cache, so
// the runtime service is limited to the Go standard library. Only the hand-
// full of verbs the controller and the admission webhook need are implemented:
// server-side apply, get, list, JSON merge patch and delete.
package kube

import (
	"bytes"
	"context"
	"crypto/tls"
	"crypto/x509"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"strings"
	"time"
)

// Resource identifies a Kubernetes resource type.
type Resource struct {
	Group      string
	Version    string
	Plural     string
	Namespaced bool
}

func Core(plural string) Resource {
	return Resource{Version: "v1", Plural: plural, Namespaced: true}
}

func GroupVersion(group, version, plural string) Resource {
	return Resource{Group: group, Version: version, Plural: plural, Namespaced: true}
}

// Client talks to the Kubernetes API server.
type Client struct {
	base  *url.URL
	token string
	http  *http.Client
	// Timeout bounds a single request; the admission webhook keeps it short.
	Timeout time.Duration
}

// New builds a client against an explicit API endpoint.
func New(baseURL, token string, tlsConfig *tls.Config) (*Client, error) {
	u, err := url.Parse(baseURL)
	if err != nil {
		return nil, fmt.Errorf("parse kubernetes api url: %w", err)
	}
	transport := &http.Transport{
		Proxy:                 nil,
		TLSClientConfig:       tlsConfig,
		MaxIdleConns:          64,
		MaxIdleConnsPerHost:   32,
		IdleConnTimeout:       90 * time.Second,
		TLSHandshakeTimeout:   5 * time.Second,
		ExpectContinueTimeout: 1 * time.Second,
	}
	return &Client{
		base:    u,
		token:   token,
		http:    &http.Client{Transport: transport},
		Timeout: 15 * time.Second,
	}, nil
}

// InCluster builds a client from the projected service account credentials.
func InCluster() (*Client, error) {
	host := os.Getenv("KUBERNETES_SERVICE_HOST")
	port := os.Getenv("KUBERNETES_SERVICE_PORT")
	if host == "" || port == "" {
		return nil, fmt.Errorf("KUBERNETES_SERVICE_HOST/PORT are not set")
	}
	const dir = "/var/run/secrets/kubernetes.io/serviceaccount"
	token, err := os.ReadFile(dir + "/token")
	if err != nil {
		return nil, fmt.Errorf("read service account token: %w", err)
	}
	caPEM, err := os.ReadFile(dir + "/ca.crt")
	if err != nil {
		return nil, fmt.Errorf("read service account CA: %w", err)
	}
	pool := x509.NewCertPool()
	if !pool.AppendCertsFromPEM(caPEM) {
		return nil, fmt.Errorf("service account CA is not valid PEM")
	}
	return New("https://"+net.JoinHostPort(host, port), strings.TrimSpace(string(token)), &tls.Config{
		RootCAs:    pool,
		MinVersion: tls.VersionTLS12,
	})
}

func pathFor(r Resource, namespace, name string) string {
	var b strings.Builder
	if r.Group == "" {
		b.WriteString("/api/" + r.Version)
	} else {
		b.WriteString("/apis/" + r.Group + "/" + r.Version)
	}
	if r.Namespaced && namespace != "" {
		b.WriteString("/namespaces/" + url.PathEscape(namespace))
	}
	b.WriteString("/" + r.Plural)
	if name != "" {
		b.WriteString("/" + url.PathEscape(name))
	}
	return b.String()
}

func (c *Client) do(ctx context.Context, method, path, contentType string, body []byte) (int, []byte, error) {
	return c.request(ctx, method, path, "application/json", contentType, body)
}

func (c *Client) request(ctx context.Context, method, path, accept, contentType string, body []byte) (int, []byte, error) {
	timeout := c.Timeout
	if timeout <= 0 {
		timeout = 15 * time.Second
	}
	ctx, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()

	u := *c.base
	full := strings.TrimSuffix(c.base.Path, "/") + path
	if base, query, ok := strings.Cut(full, "?"); ok {
		u.Path, u.RawQuery = base, query
	} else {
		u.Path = full
	}
	var reader io.Reader
	if body != nil {
		reader = bytes.NewReader(body)
	}
	req, err := http.NewRequestWithContext(ctx, method, u.String(), reader)
	if err != nil {
		return 0, nil, err
	}
	req.Header.Set("Accept", accept)
	if contentType != "" {
		req.Header.Set("Content-Type", contentType)
	}
	if c.token != "" {
		req.Header.Set("Authorization", "Bearer "+c.token)
	}
	resp, err := c.http.Do(req)
	if err != nil {
		return 0, nil, fmt.Errorf("%s %s: %w", method, path, err)
	}
	defer resp.Body.Close()
	data, err := io.ReadAll(io.LimitReader(resp.Body, 8<<20))
	if err != nil {
		return resp.StatusCode, nil, fmt.Errorf("%s %s: read body: %w", method, path, err)
	}
	return resp.StatusCode, data, nil
}

func statusError(method, path string, status int, body []byte) error {
	var payload struct {
		Message string `json:"message"`
		Reason  string `json:"reason"`
		Code    int    `json:"code"`
	}
	_ = json.Unmarshal(body, &payload)
	message := payload.Message
	if message == "" {
		message = strings.TrimSpace(string(body))
		if len(message) > 400 {
			message = message[:400]
		}
	}
	return fmt.Errorf("%s %s: %d %s", method, path, status, message)
}

// IsAlreadyExists reports whether err is the API server's 409 response. It is
// deliberately narrow: only a conflict is a benign creation race.
func IsAlreadyExists(err error) bool {
	return err != nil && strings.Contains(err.Error(), ": 409 ")
}

// ApplyObject creates or updates obj with server-side apply.
func (c *Client) ApplyObject(ctx context.Context, fieldManager string, r Resource, namespace, name string, obj map[string]any) (map[string]any, error) {
	body, err := json.Marshal(obj)
	if err != nil {
		return nil, fmt.Errorf("encode object: %w", err)
	}
	path := pathFor(r, namespace, name)
	query := "?fieldManager=" + url.QueryEscape(fieldManager) + "&force=true"
	var lastErr error
	for attempt := 0; attempt < 3; attempt++ {
		status, data, err := c.do(ctx, http.MethodPatch, path+query, "application/apply-patch+yaml", body)
		if err != nil {
			return nil, err
		}
		switch {
		case status >= 200 && status < 300:
			out := map[string]any{}
			if len(data) > 0 {
				if err := json.Unmarshal(data, &out); err != nil {
					return nil, fmt.Errorf("decode applied object: %w", err)
				}
			}
			return out, nil
		case status == http.StatusConflict && attempt < 2:
			lastErr = statusError("PATCH", path, status, data)
			time.Sleep(time.Duration(100*(attempt+1)) * time.Millisecond)
		default:
			return nil, statusError("PATCH", path, status, data)
		}
	}
	return nil, lastErr
}

// CreateObject creates obj. A 409 means somebody else won the race.
func (c *Client) CreateObject(ctx context.Context, r Resource, namespace string, obj map[string]any) (map[string]any, error) {
	body, err := json.Marshal(obj)
	if err != nil {
		return nil, fmt.Errorf("encode object: %w", err)
	}
	path := pathFor(r, namespace, "")
	status, data, err := c.do(ctx, http.MethodPost, path, "application/json", body)
	if err != nil {
		return nil, err
	}
	if status < 200 || status >= 300 {
		return nil, statusError("POST", path, status, data)
	}
	out := map[string]any{}
	if err := json.Unmarshal(data, &out); err != nil {
		return nil, fmt.Errorf("decode created object: %w", err)
	}
	return out, nil
}

// UpdateObject replaces obj with optimistic concurrency: the caller must keep
// metadata.resourceVersion from the last read.
func (c *Client) UpdateObject(ctx context.Context, r Resource, namespace, name string, obj map[string]any) (map[string]any, error) {
	body, err := json.Marshal(obj)
	if err != nil {
		return nil, fmt.Errorf("encode object: %w", err)
	}
	path := pathFor(r, namespace, name)
	status, data, err := c.do(ctx, http.MethodPut, path, "application/json", body)
	if err != nil {
		return nil, err
	}
	if status < 200 || status >= 300 {
		return nil, statusError("PUT", path, status, data)
	}
	out := map[string]any{}
	if err := json.Unmarshal(data, &out); err != nil {
		return nil, fmt.Errorf("decode updated object: %w", err)
	}
	return out, nil
}

// GetObject returns the object and whether it exists.
func (c *Client) GetObject(ctx context.Context, r Resource, namespace, name string) (map[string]any, bool, error) {
	path := pathFor(r, namespace, name)
	status, data, err := c.do(ctx, http.MethodGet, path, "", nil)
	if err != nil {
		return nil, false, err
	}
	if status == http.StatusNotFound {
		return nil, false, nil
	}
	if status < 200 || status >= 300 {
		return nil, false, statusError("GET", path, status, data)
	}
	out := map[string]any{}
	if err := json.Unmarshal(data, &out); err != nil {
		return nil, false, fmt.Errorf("decode %s: %w", path, err)
	}
	return out, true, nil
}

// ListObjects lists objects, optionally filtered by a label selector.
func (c *Client) ListObjects(ctx context.Context, r Resource, namespace, labelSelector string) ([]map[string]any, error) {
	path := pathFor(r, namespace, "")
	if labelSelector != "" {
		path += "?labelSelector=" + url.QueryEscape(labelSelector)
	}
	status, data, err := c.do(ctx, http.MethodGet, path, "", nil)
	if err != nil {
		return nil, err
	}
	if status < 200 || status >= 300 {
		return nil, statusError("GET", path, status, data)
	}
	var list struct {
		Items []map[string]any `json:"items"`
	}
	if err := json.Unmarshal(data, &list); err != nil {
		return nil, fmt.Errorf("decode %s: %w", path, err)
	}
	return list.Items, nil
}

// ListObjectsPresent distinguishes a missing/null items response from a
// successfully read empty array. Callers must not treat absence as empty.
func (c *Client) ListObjectsPresent(ctx context.Context, r Resource, namespace, labelSelector string) ([]map[string]any, bool, error) {
	path := pathFor(r, namespace, "")
	if labelSelector != "" {
		path += "?labelSelector=" + url.QueryEscape(labelSelector)
	}
	status, data, err := c.do(ctx, http.MethodGet, path, "", nil)
	if err != nil {
		return nil, false, err
	}
	if status < 200 || status >= 300 {
		return nil, false, statusError("GET", path, status, data)
	}
	var list struct {
		Items *[]map[string]any `json:"items"`
	}
	if err := json.Unmarshal(data, &list); err != nil {
		return nil, false, fmt.Errorf("decode %s: %w", path, err)
	}
	if list.Items == nil {
		return nil, false, nil
	}
	return *list.Items, true, nil
}

// PatchObject applies a JSON merge patch.
func (c *Client) PatchObject(ctx context.Context, r Resource, namespace, name string, patch map[string]any) (map[string]any, error) {
	body, err := json.Marshal(patch)
	if err != nil {
		return nil, fmt.Errorf("encode patch: %w", err)
	}
	path := pathFor(r, namespace, name)
	status, data, err := c.do(ctx, http.MethodPatch, path, "application/merge-patch+json", body)
	if err != nil {
		return nil, err
	}
	if status < 200 || status >= 300 {
		return nil, statusError("PATCH", path, status, data)
	}
	out := map[string]any{}
	if len(data) > 0 {
		if err := json.Unmarshal(data, &out); err != nil {
			return nil, fmt.Errorf("decode patched object: %w", err)
		}
	}
	return out, nil
}

// DeleteObject removes an object, treating a missing object as success.
func (c *Client) DeleteObject(ctx context.Context, r Resource, namespace, name string) error {
	path := pathFor(r, namespace, name)
	status, data, err := c.do(ctx, http.MethodDelete, path, "", nil)
	if err != nil {
		return err
	}
	if status == http.StatusNotFound {
		return nil
	}
	if status < 200 || status >= 300 {
		return statusError("DELETE", path, status, data)
	}
	return nil
}

// ServerVersion is used as a liveness/readiness signal for the API connection.
func (c *Client) ServerVersion(ctx context.Context) (string, error) {
	status, data, err := c.do(ctx, http.MethodGet, "/version", "", nil)
	if err != nil {
		return "", err
	}
	if status < 200 || status >= 300 {
		return "", statusError("GET", "/version", status, data)
	}
	var v struct {
		GitVersion string `json:"gitVersion"`
	}
	if err := json.Unmarshal(data, &v); err != nil {
		return "", fmt.Errorf("decode version: %w", err)
	}
	return v.GitVersion, nil
}

// DeleteOwnedObject atomically pins deletion to the object observed by the
// controller. Foreground deletion keeps the parent until dependents retire.
func (c *Client) DeleteOwnedObject(ctx context.Context, r Resource, namespace, name, uid string) error {
	return c.deleteUID(ctx, r, namespace, name, uid, "Foreground")
}

// DeleteDependentPod leaves the Pod's normal preStop and termination grace
// intact, without requiring an update to remove a foreground finalizer.
func (c *Client) DeleteDependentPod(ctx context.Context, namespace, name, uid string) error {
	return c.deleteUID(ctx, Core("pods"), namespace, name, uid, "Background")
}

func (c *Client) deleteUID(ctx context.Context, r Resource, namespace, name, uid, propagation string) error {
	if uid == "" || name == "" || namespace == "" {
		return fmt.Errorf("missing deletion identity")
	}
	path := pathFor(r, namespace, name)
	body, err := json.Marshal(map[string]any{"apiVersion": "v1", "kind": "DeleteOptions", "propagationPolicy": propagation, "preconditions": map[string]string{"uid": uid}})
	if err != nil {
		return err
	}
	status, data, err := c.do(ctx, http.MethodDelete, path, "application/json", body)
	if err != nil {
		return err
	}
	if status == http.StatusNotFound {
		return nil
	}
	if status < 200 || status >= 300 {
		return statusError("DELETE", path, status, data)
	}
	return nil
}

// TrainingLog returns only a bounded snippet. The caller must verify the
// execution identity both before and after this name-based read.
func (c *Client) TrainingLog(ctx context.Context, namespace, name string) (string, error) {
	if namespace == "" || name == "" {
		return "", fmt.Errorf("missing training log identity")
	}
	path := pathFor(Core("pods"), namespace, name) + "/log?container=task&tailLines=100&limitBytes=12288"
	// Kubernetes negotiates the log endpoint before returning the stream.
	// A plain-text-only Accept header returns 406 on our API.
	status, data, err := c.request(ctx, http.MethodGet, path, "*/*", "", nil)
	if err != nil {
		return "", err
	}
	if status != http.StatusOK || len(data) > 12288 {
		return "", fmt.Errorf("training log unavailable")
	}
	return string(data), nil
}
