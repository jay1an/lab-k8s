package kube

import (
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func listClient(t *testing.T, handler http.HandlerFunc) *Client {
	t.Helper()
	server := httptest.NewServer(handler)
	t.Cleanup(server.Close)
	c, err := New(server.URL, "", nil)
	if err != nil {
		t.Fatal(err)
	}
	return c
}

func TestListObjectsRejectsPartialResults(t *testing.T) {
	const start = `{"metadata":{"continue":"page2","resourceVersion":"70"},"items":[{"metadata":{"uid":"a","name":"p"}}]}`
	for _, tc := range []struct{ name, first, second string }{
		{"absent", `{}`, ""},
		{"null", `{"items":null}`, ""},
		{"null row", `{"items":[null]}`, ""},
		{"row without identity", `{"items":[{"spec":{}}]}`, ""},
		{"version missing", `{"metadata":{"continue":"page2"},"items":[]}`, ""},
		{"remaining without token", `{"metadata":{"remainingItemCount":1},"items":[]}`, ""},
		{"version changed", start, `{"metadata":{"resourceVersion":"80"},"items":[]}`},
		{"version lost", start, `{"items":[]}`},
		{"token loop", start, start},
		{"expired", start, ""},
		{"missing second collection", start, `{"metadata":{"resourceVersion":"70"}}`},
		{"duplicate UID", start, `{"metadata":{"resourceVersion":"70"},"items":[{"metadata":{"uid":"a","name":"p"}}]}`},
	} {
		t.Run(tc.name, func(t *testing.T) {
			calls := 0
			c := listClient(t, func(w http.ResponseWriter, r *http.Request) {
				calls++
				if calls > 2 {
					t.Error("repeated request")
					w.WriteHeader(500)
					return
				}
				if calls == 1 {
					fmt.Fprint(w, tc.first)
					return
				}
				if tc.second == "" {
					w.WriteHeader(http.StatusGone)
					return
				}
				fmt.Fprint(w, tc.second)
			})
			if objects, err := c.ListObjects(t.Context(), Core("pods"), "", ""); err == nil || objects != nil {
				t.Fatal("accepted partial inventory")
			}
		})
	}
}

func TestListObjectsCollectsOneSnapshot(t *testing.T) {
	const selector = "app=workspace,owner in (a,b)"
	const token = "A+/Z b=?"
	c := listClient(t, func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/api/v1/namespaces/lab/pods" || r.URL.Query().Get("labelSelector") != selector {
			t.Error("collection scope changed between pages")
		}
		switch r.URL.Query().Get("continue") {
		case "":
			_ = json.NewEncoder(w).Encode(map[string]any{"metadata": map[string]any{"resourceVersion": "1", "continue": token},
				"items": []any{map[string]any{"metadata": map[string]any{"name": "p1", "uid": "a"}}}})
		case token:
			fmt.Fprint(w, `{"metadata":{"resourceVersion":"1"},"items":[{"metadata":{"name":"p2","uid":"b"}}]}`)
		default:
			t.Error("continuation token corrupted")
			w.WriteHeader(400)
		}
	})
	got, present, err := c.ListObjectsPresent(t.Context(), Core("pods"), "lab", selector)
	if err != nil || !present || len(got) != 2 || got[1]["metadata"].(map[string]any)["name"] != "p2" {
		t.Fatalf("pages: %+v %v", got, err)
	}
}

func TestListObjectsNeverTruncatesAtByteLimit(t *testing.T) {
	const first = `{"items":[]}`
	c := listClient(t, func(w http.ResponseWriter, r *http.Request) {
		fmt.Fprint(w, first, strings.Repeat(" ", (8<<20)-len(first)), "x")
	})
	if _, err := c.ListObjects(t.Context(), Core("pods"), "", ""); err == nil {
		t.Fatal("accepted truncated list")
	}
}

func TestConflictUsesHTTPStatus(t *testing.T) {
	for _, code := range []int{409, 500} {
		err := statusError(http.MethodPost, "/test", code, []byte(`{"message":"previous attempt: 409 conflict"}`))
		if IsConflict(fmt.Errorf("create: %w", err)) != (code == 409) {
			t.Errorf("wrong classification for HTTP %d", code)
		}
	}
}
