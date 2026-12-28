package kube

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestVersionListIsCurrentPartialAndComplete(t *testing.T) {
	const item = `{"kind":"PartialObjectMetadata","apiVersion":"meta.k8s.io/v1","metadata":{"namespace":"ns","name":"default","uid":"a","resourceVersion":"seen"}}`
	const body = `{"kind":"PartialObjectMetadataList","apiVersion":"meta.k8s.io/v1","metadata":{"resourceVersion":"now"},"items":[` + item + `]}`
	for _, tc := range []struct {
		name, response string
		status         int
		valid, present bool
	}{
		{"ready", body, 200, true, true},
		{"empty", strings.Replace(body, item, "", 1), 200, true, false},
		{"deleting", strings.Replace(body, `"uid"`, `"deletionTimestamp":"2026-01-01","uid"`, 1), 200, true, false},
		{"not supported", "", 406, false, false},
		{"truncated", body[:len(body)-2], 200, false, false},
		{"partial", strings.Replace(body, `"now"`, `"now","continue":"next"`, 1), 200, false, false},
		{"no list version", strings.Replace(body, `"now"`, `""`, 1), 200, false, false},
		{"no item version", strings.Replace(body, `"seen"`, `""`, 1), 200, false, false},
		{"missing namespace", strings.Replace(body, `"ns"`, `""`, 1), 200, false, false},
		{"missing uid", strings.Replace(body, `"a"`, `""`, 1), 200, false, false},
		{"not metadata", strings.Replace(body, "PartialObjectMetadataList", "ServiceAccountList", 1), 200, false, false},
		{"duplicate", strings.Replace(body, item, item+","+item, 1), 200, false, false},
		{"null items", strings.Replace(body, "["+item+"]", "null", 1), 200, false, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if r.Method != "GET" || r.URL.Path != "/api/v1/serviceaccounts" ||
					r.Header.Get("Accept") != metadataList || r.URL.Query().Get("fieldSelector") != "metadata.name=default" || len(r.URL.Query()) != 1 {
					t.Errorf("unexpected metadata request %s %s", r.Method, r.URL)
				}
				w.WriteHeader(tc.status)
				_, _ = w.Write([]byte(tc.response))
			}))
			defer server.Close()
			client, err := New(server.URL, "", nil)
			if err != nil {
				t.Fatal(err)
			}
			got, err := client.ListVersions(context.Background(), Core("serviceaccounts"), "", "metadata.name=default")
			if (err == nil) != tc.valid {
				t.Fatal("wrong list result", err)
			}
			v := got[NamespacedName{Namespace: "ns", Name: "default"}]
			if !tc.valid && got != nil || v.Valid() != tc.present || tc.present && v != (ObjectVersion{UID: "a", ResourceVersion: "seen"}) {
				t.Fatal("untrusted version list", got)
			}
		})
	}
}

func TestVersionAtConfirmsObjectAndLiveness(t *testing.T) {
	key := NamespacedName{Namespace: "space", Name: "object"}
	for _, modify := range []string{"", "name", "namespace", "uid", "resourceVersion", "deletionTimestamp"} {
		meta := map[string]any{"name": "object", "namespace": "space", "uid": "one", "resourceVersion": "v"}
		if modify == "deletionTimestamp" {
			meta[modify] = "2026-01-01"
		} else if modify != "" {
			delete(meta, modify)
		}
		got := VersionAt(map[string]any{"metadata": meta}, key)
		if got.Valid() != (modify == "") {
			t.Errorf("wrong proof after changing %s", modify)
		}
	}
}

func TestSingleNamespaceVersionInventory(t *testing.T) {
	const item = `{"kind":"PartialObjectMetadata","apiVersion":"meta.k8s.io/v1","metadata":{"namespace":"storage","name":"job","uid":"u","resourceVersion":"1"}}`
	const ok = `{"kind":"PartialObjectMetadataList","apiVersion":"meta.k8s.io/v1","metadata":{"resourceVersion":"5"},"items":[` + item + `]}`
	jobs := GroupVersion("longhorn.io", "v1beta2", "recurringjobs")
	for _, tc := range []struct {
		description, reply string
		valid              bool
	}{
		{"complete", ok, true},
		{"wrong namespace", strings.Replace(ok, `"storage"`, `"other"`, 1), false},
		{"unreturned entries", strings.Replace(ok, `"5"`, `"5","remainingItemCount":2`, 1), false},
		{"duplicate uid", strings.Replace(ok, item, item+","+strings.Replace(item, `"job"`, `"second"`, 1), 1), false},
		{"incomplete", strings.Replace(ok, `"5"`, `"5","continue":"more"`, 1), false},
	} {
		t.Run(tc.description, func(t *testing.T) {
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if r.Method != http.MethodGet || r.URL.RequestURI() != "/apis/longhorn.io/v1beta2/namespaces/storage/recurringjobs" || r.Header.Get("Accept") != metadataList {
					t.Error("unexpected inventory request", r.URL)
				}
				_, _ = w.Write([]byte(tc.reply))
			}))
			defer server.Close()
			c, err := New(server.URL, "", nil)
			if err != nil {
				t.Fatal(err)
			}
			result, err := c.ListNamespaceVersions(context.Background(), jobs, "storage")
			if tc.valid != (err == nil) || tc.valid != result[NamespacedName{Namespace: "storage", Name: "job"}].Valid() || (!tc.valid && result != nil) {
				t.Fatalf("unexpected inventory: %v err=%v", result, err)
			}
		})
	}
	var unused *Client
	for _, ns := range []string{"", "..", "storage/second"} {
		if _, err := unused.ListNamespaceVersions(context.Background(), jobs, ns); err == nil {
			t.Error("wrong scope", ns)
		}
	}
	jobs.Namespaced = false
	if _, err := unused.ListNamespaceVersions(context.Background(), jobs, "storage"); err == nil {
		t.Error("cluster inventory allowed")
	}
}
