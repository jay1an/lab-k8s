package kube

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestApplyObjectUsesServerSideApply(t *testing.T) {
	var got struct {
		method, path, query, contentType, auth string
		body                                   map[string]any
	}
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		got.method = r.Method
		got.path = r.URL.Path
		got.query = r.URL.RawQuery
		got.contentType = r.Header.Get("Content-Type")
		got.auth = r.Header.Get("Authorization")
		_ = json.NewDecoder(r.Body).Decode(&got.body)
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"apiVersion":"v1","kind":"ConfigMap","metadata":{"name":"state"}}`))
	}))
	defer server.Close()

	client, err := New(server.URL, "token-1", nil)
	if err != nil {
		t.Fatalf("new client: %v", err)
	}
	obj := map[string]any{"apiVersion": "v1", "kind": "ConfigMap", "metadata": map[string]any{"name": "state", "namespace": "lab"}}
	out, err := client.ApplyObject(context.Background(), "lab-runtime", Core("configmaps"), "lab", "state", obj)
	if err != nil {
		t.Fatalf("apply: %v", err)
	}
	if got.method != http.MethodPatch {
		t.Errorf("method = %s, want PATCH", got.method)
	}
	if got.path != "/api/v1/namespaces/lab/configmaps/state" {
		t.Errorf("path = %s", got.path)
	}
	if !strings.Contains(got.query, "fieldManager=lab-runtime") || !strings.Contains(got.query, "force=true") {
		t.Errorf("query = %s", got.query)
	}
	if got.contentType != "application/apply-patch+yaml" {
		t.Errorf("content type = %s", got.contentType)
	}
	if got.auth != "Bearer token-1" {
		t.Errorf("authorization = %s", got.auth)
	}
	if name := out["metadata"].(map[string]any)["name"]; name != "state" {
		t.Errorf("returned object name = %v", name)
	}
}

func TestGetObjectHandlesNotFound(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if strings.HasSuffix(r.URL.Path, "/missing") {
			http.NotFound(w, r)
			return
		}
		_, _ = w.Write([]byte(`{"metadata":{"name":"present"}}`))
	}))
	defer server.Close()
	client, _ := New(server.URL, "", nil)

	obj, found, err := client.GetObject(context.Background(), Core("namespaces"), "", "present")
	if err != nil || !found || obj == nil {
		t.Fatalf("present lookup: obj=%v found=%v err=%v", obj, found, err)
	}
	_, found, err = client.GetObject(context.Background(), Core("namespaces"), "", "missing")
	if err != nil || found {
		t.Fatalf("missing lookup: found=%v err=%v", found, err)
	}
}

func TestApplyObjectRetriesConflict(t *testing.T) {
	attempts := 0
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		attempts++
		if attempts == 1 {
			w.WriteHeader(http.StatusConflict)
			_, _ = w.Write([]byte(`{"message":"the object has been modified"}`))
			return
		}
		_, _ = w.Write([]byte(`{"ok":true}`))
	}))
	defer server.Close()
	client, _ := New(server.URL, "", nil)
	if _, err := client.ApplyObject(context.Background(), "fm", Core("configmaps"), "lab", "x", map[string]any{}); err != nil {
		t.Fatalf("apply: %v", err)
	}
	if attempts != 2 {
		t.Fatalf("attempts = %d, want 2", attempts)
	}
}

func TestServerVersionSurfacesAPIStatus(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/version" {
			t.Fatalf("unexpected path %s", r.URL.Path)
		}
		w.WriteHeader(http.StatusForbidden)
		_, _ = w.Write([]byte(`{"message":"forbidden"}`))
	}))
	defer server.Close()
	client, _ := New(server.URL, "", nil)
	if _, err := client.ServerVersion(context.Background()); err == nil {
		t.Fatal("expected an error for a 403 response")
	}
}
