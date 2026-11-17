package main

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strconv"
	"strings"
	"testing"
	"time"
)

// Fake API mirrors the real one: a create request must not carry
// resourceVersion; duplicate names return 409; updates require the current one.
func TestPublishCreatesThenUpdatesTelemetryConfigMap(t *testing.T) {
	stored := map[string]map[string]any{}
	version := 1
	posts, puts := 0, 0
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		name := strings.TrimPrefix(r.URL.Path, "/api/v1/namespaces/lab-resources/configmaps")
		name = strings.TrimPrefix(name, "/")
		switch r.Method {
		case http.MethodGet:
			object, ok := stored[name]
			if !ok {
				w.WriteHeader(http.StatusNotFound)
				return
			}
			_ = json.NewEncoder(w).Encode(object)
		case http.MethodPost:
			posts++
			var object map[string]any
			_ = json.NewDecoder(r.Body).Decode(&object)
			meta := object["metadata"].(map[string]any)
			if meta["resourceVersion"] != nil {
				w.WriteHeader(http.StatusUnprocessableEntity)
				_, _ = w.Write([]byte(`{"message":"resourceVersion should not be set on objects to be created"}`))
				return
			}
			if _, exists := stored[meta["name"].(string)]; exists {
				w.WriteHeader(http.StatusConflict)
				return
			}
			meta["resourceVersion"] = strconv.Itoa(version)
			stored[meta["name"].(string)] = object
			version++
			w.WriteHeader(http.StatusCreated)
		case http.MethodPut:
			puts++
			var object map[string]any
			_ = json.NewDecoder(r.Body).Decode(&object)
			meta := object["metadata"].(map[string]any)
			current, ok := stored[meta["name"].(string)]
			if !ok || meta["resourceVersion"] != current["metadata"].(map[string]any)["resourceVersion"] {
				w.WriteHeader(http.StatusConflict)
				return
			}
			meta["resourceVersion"] = strconv.Itoa(version)
			stored[meta["name"].(string)] = object
			version++
		}
	}))
	defer server.Close()
	c := &client{base: server.URL, token: "t", http: server.Client()}
	first, err := parseSMI("0, GPU-1, Tesla T4, 15360, 0, 0\n1, GPU-2, Tesla T4, 15360, 1024, 50\n", time.Now())
	if err != nil {
		t.Fatal(err)
	}
	if err := c.publish(context.Background(), "lab-resources", "lab-t4-01", first); err != nil {
		t.Fatalf("create: %v", err)
	}
	time.Sleep(5 * time.Millisecond)
	second, err := parseSMI("0, GPU-1, Tesla T4, 15360, 512, 7\n1, GPU-2, Tesla T4, 15360, 2048, 90\n", time.Now())
	if err != nil {
		t.Fatal(err)
	}
	if err := c.publish(context.Background(), "lab-resources", "lab-t4-01", second); err != nil {
		t.Fatalf("update: %v", err)
	}
	if posts != 2 || puts != 1 {
		t.Fatalf("expected create+conflict+PUT only: posts=%d puts=%d", posts, puts)
	}
	object := stored["lab-t4-01"]
	if object["metadata"].(map[string]any)["resourceVersion"] != "2" {
		t.Fatalf("version did not advance: %+v", object["metadata"])
	}
	var readback sample
	_ = json.Unmarshal([]byte(object["data"].(map[string]any)["sample"].(string)), &readback)
	if len(readback.GPUs) != 2 || readback.GPUs[0].MemoryUsed != 512 || *readback.GPUs[1].Utilization != 90 {
		t.Fatalf("second sample not stored: %+v", readback.GPUs)
	}
	if !readback.ObservedAt.After(first.ObservedAt) && !readback.ObservedAt.Equal(second.ObservedAt) {
		t.Fatalf("observed time did not update: %v", readback.ObservedAt)
	}
}
