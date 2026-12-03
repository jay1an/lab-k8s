package policy

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestActivePodsUsesExactQuery(t *testing.T) {
	const owner = "913005cc-de2e-4ecc-a987-8dd770bcaf98"
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodGet || r.URL.Path != "/internal/v1/workspaces/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa/active-pods" {
			t.Errorf("request = %s %s", r.Method, r.URL.Path)
			http.NotFound(w, r)
			return
		}
		q := r.URL.Query()
		for key, want := range map[string]string{"owner_id": owner, "namespace": "coder-u-913005cc-de2e-4ecc-a987-8dd770bcaf98", "build_id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", "reservation_id": "cccccccc-cccc-4ccc-8ccc-cccccccccccc", "spec_revision": "3"} {
			if q.Get(key) != want {
				t.Errorf("%s = %q, want %q", key, q.Get(key), want)
			}
		}
		_ = json.NewEncoder(w).Encode(map[string]any{"workspace_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "build_id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", "reservation_id": "cccccccc-cccc-4ccc-8ccc-cccccccccccc", "spec_revision": 3, "namespace": "coder-u-913005cc-de2e-4ecc-a987-8dd770bcaf98", "reservation_state": "COMMITTED", "pods": []any{map[string]any{"name": "old", "uid": "uid"}}, "pod_uids": []string{"uid"}})
	}))
	defer server.Close()
	got, err := New(server.URL, "token").ActivePods(context.Background(), ActivePodsRequest{
		WorkspaceID: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", OwnerID: owner,
		Namespace:     "coder-u-913005cc-de2e-4ecc-a987-8dd770bcaf98",
		BuildID:       "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
		ReservationID: "cccccccc-cccc-4ccc-8ccc-cccccccccccc", SpecRevision: 3,
	})
	if err != nil || len(got.Pods) != 1 || got.PodUIDs[0] != "uid" {
		t.Fatalf("active pods = %+v %v", got, err)
	}
}
