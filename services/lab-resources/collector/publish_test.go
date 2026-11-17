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

func TestPublishCreatesThenUpdatesTelemetryConfigMap(t *testing.T) {
	stored := map[string]map[string]any{}
	version := 1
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
			var object map[string]any
			_ = json.NewDecoder(r.Body).Decode(&object)
			meta := object["metadata"].(map[string]any)
			meta["resourceVersion"] = strconv.Itoa(version)
			stored[meta["name"].(string)] = object
			version++
			w.WriteHeader(http.StatusCreated)
		case http.MethodPut:
			var object map[string]any
			_ = json.NewDecoder(r.Body).Decode(&object)
			meta := object["metadata"].(map[string]any)
			if meta["resourceVersion"] == nil {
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
	doc, err := parseSMI("0, GPU-1, Tesla T4, 15360, 0, 0\n1, GPU-2, Tesla T4, 15360, 1024, 50\n", time.Now())
	if err != nil {
		t.Fatal(err)
	}
	for i := 0; i < 2; i++ {
		if err := c.publish(context.Background(), "lab-resources", "lab-t4-01", doc); err != nil {
			t.Fatalf("publish %d: %v", i, err)
		}
	}
	object := stored["lab-t4-01"]
	var readback sample
	_ = json.Unmarshal([]byte(object["data"].(map[string]any)["sample"].(string)), &readback)
	if len(readback.GPUs) != 2 || readback.GPUs[1].MemoryUsed != 1024 || *readback.GPUs[1].Utilization != 50 {
		t.Fatalf("readback: %+v", readback.GPUs)
	}
}
