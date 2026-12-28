package controller

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"

	"lab.example.org/lab-runtime/internal/homebackup"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

const jobsEndpoint = "/apis/longhorn.io/v1beta2/namespaces/longhorn-system/recurringjobs"

func TestPersonalScheduleInventoryOnlyProvesAbsence(t *testing.T) {
	for _, tc := range []struct {
		mode                  string
		gets, deletes, errors int
	}{
		{"absent", 0, 0, 0},
		{"owned", 1, 1, 0},
		{"unrelated-owner", 1, 0, 1},
		{"not-personal", 1, 0, 1},
		{"gone-after-list", 1, 0, 0},
		{"replaced", 1, 0, 1},
		{"missing-uid", 1, 0, 1},
		{"conflicting-delete", 1, 1, 1},
		{"forbidden-list", 2, 1, 0},
		{"partial-list", 2, 1, 0},
	} {
		t.Run(tc.mode, func(t *testing.T) {
			users := []policy.User{{UserID: "first"}, {UserID: "second"}}
			users[1].Home.BackupEnabled = true
			users[1].Home.BackupFrequency = "manual"
			first := homebackup.JobNameForOwner(users[0].UserID)
			second := homebackup.JobNameForOwner(users[1].UserID)
			var mu sync.Mutex
			lists, gets, deletes := 0, 0, 0
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				mu.Lock()
				defer mu.Unlock()
				send := json.NewEncoder(w)
				switch {
				case r.Method == "GET" && r.URL.Path == jobsEndpoint:
					lists++
					if tc.mode == "forbidden-list" {
						w.WriteHeader(http.StatusForbidden)
						return
					}
					items := []any{}
					meta := map[string]any{"resourceVersion": "current"}
					if tc.mode == "partial-list" {
						meta["continue"] = "more"
					} else if tc.mode != "absent" {
						items = append(items, map[string]any{"kind": "PartialObjectMetadata", "apiVersion": "meta.k8s.io/v1",
							"metadata": map[string]any{"name": first, "namespace": "longhorn-system", "resourceVersion": "1", "uid": "current-uid"}})
					}
					_ = send.Encode(map[string]any{"kind": "PartialObjectMetadataList", "apiVersion": "meta.k8s.io/v1", "metadata": meta, "items": items})
				case r.Method == "GET" && (r.URL.Path == jobsEndpoint+"/"+first || r.URL.Path == jobsEndpoint+"/"+second):
					gets++
					if r.URL.Path == jobsEndpoint+"/"+second || tc.mode == "gone-after-list" {
						http.NotFound(w, r)
						return
					}
					labels := map[string]any{project.OwnerIDLabel: users[0].UserID, "lab.example/home-backup": "true"}
					if tc.mode == "unrelated-owner" {
						labels[project.OwnerIDLabel] = "different"
					}
					if tc.mode == "not-personal" {
						delete(labels, "lab.example/home-backup")
					}
					meta := map[string]any{"name": first, "uid": "current-uid", "labels": labels}
					if tc.mode == "replaced" {
						meta["uid"] = "new-uid"
					}
					if tc.mode == "missing-uid" {
						delete(meta, "uid")
					}
					_ = send.Encode(map[string]any{"metadata": meta})
				case r.Method == "DELETE" && r.URL.Path == jobsEndpoint+"/"+first:
					deletes++
					var opts map[string]any
					if json.NewDecoder(r.Body).Decode(&opts) != nil || nestedMap(opts, "preconditions")["uid"] != "current-uid" {
						t.Error("delete must require the UID from the named GET")
					}
					if tc.mode == "conflicting-delete" {
						w.WriteHeader(409)
					}
				default:
					t.Error("unexpected request", r.Method, r.URL)
					w.WriteHeader(400)
				}
			}))
			defer server.Close()
			client, err := kube.New(server.URL, "", nil)
			if err != nil {
				t.Fatal(err)
			}
			c := Controller{Client: client}
			errs := c.syncHomeSchedules(context.Background(), users, newProjectionPass(client, nil))
			mu.Lock()
			defer mu.Unlock()
			if lists != 1 || gets != tc.gets || deletes != tc.deletes || len(errs) != tc.errors {
				t.Fatalf("lists=%d gets=%d deletes=%d errors=%v", lists, gets, deletes, errs)
			}
		})
	}
}

func TestPersonalScheduleReadCostAndScope(t *testing.T) {
	var mu sync.Mutex
	lists, gets := 0, 0
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		defer mu.Unlock()
		if r.Method == "GET" && r.URL.Path == jobsEndpoint {
			lists++
			fmt.Fprint(w, `{"kind":"PartialObjectMetadataList","apiVersion":"meta.k8s.io/v1","metadata":{"resourceVersion":"now"},"items":[]}`)
			return
		}
		if r.Method != "GET" || !strings.HasPrefix(r.URL.Path, jobsEndpoint+"/lab-home-") {
			t.Error(r.Method, r.URL)
		}
		gets++
		http.NotFound(w, r)
	}))
	defer server.Close()
	client, err := kube.New(server.URL, "", nil)
	if err != nil {
		t.Fatal(err)
	}
	c := Controller{Client: client}
	users := make([]policy.User, 128)
	for i := range users {
		users[i].UserID = fmt.Sprintf("student-%d", i)
	}
	for _, n := range []int{0, 1, 2, 7, 128, 128} {
		if errs := c.syncHomeSchedules(context.Background(), users[:n], newProjectionPass(client, nil)); len(errs) > 0 {
			t.Fatal(errs)
		}
	}
	// Automatic schedules must still be reconciled even if the inventory is empty.
	users[0].Home.BackupEnabled = true
	users[0].Home.BackupFrequency = "invalid"
	errs := c.syncHomeSchedules(context.Background(), users, newProjectionPass(client, nil))
	if len(errs) != 1 || !strings.Contains(errs[0].Error(), "student-0 backup settings") {
		t.Fatal(errs)
	}
	// Optional lists share one time limit. An exhausted limit must not leak
	// into the original named requests or create false evidence of absence.
	pass := newProjectionPass(client, nil)
	pass.listBudget = 0
	if errs := c.syncHomeSchedules(context.Background(), users[1:3], pass); len(errs) > 0 {
		t.Fatal(errs)
	}
	if len(pass.failedLists) != 1 || pass.failedLists[0] != "recurringjobs" {
		t.Fatalf("missing fallback signal: %v", pass.failedLists)
	}
	mu.Lock()
	defer mu.Unlock()
	if lists != 5 || gets != 3 {
		t.Fatal(lists, gets)
	}
}
