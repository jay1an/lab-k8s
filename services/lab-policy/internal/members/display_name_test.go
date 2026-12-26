package members

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"slices"
	"sync"
	"testing"

	"github.com/google/uuid"
)

func TestNameUpdateRequiresCurrentBoundProfile(t *testing.T) {
	const name = "梅佳"
	for _, tc := range []struct {
		scenario string
		failure  error
		writes   int
	}{
		{"normal", nil, 1}, {"legacy default", nil, 1}, {"already done", nil, 0},
		{"unknown name", ErrMismatch, 0}, {"unrelated binding", ErrMismatch, 0},
		{"suspended", ErrMismatch, 0}, {"other group", ErrMismatch, 0},
		{"validation", ErrName, 1}, {"unconfirmed", ErrDirectory, 1},
		{"lost reply", ErrDirectory, 1}, {"suspended after write", ErrMismatch, 1},
	} {
		t.Run(tc.scenario, func(t *testing.T) {
			group := uuid.New()
			account := Target{ID: uuid.New(), Binding: uuid.New(), Username: "2027001", Role: "student"}
			row := User{ID: account.ID, Username: account.Username, Verified: true, Enabled: true,
				Email: Address(account.Binding), First: "@" + account.Username, Last: "同学", Actions: []string{"UPDATE_PASSWORD"}}
			membership := group
			switch tc.scenario {
			case "legacy default":
				row.First = account.Username
			case "already done":
				row.First = name
			case "unknown name":
				row.First = "张明"
			case "unrelated binding":
				row.Email = Address(uuid.New())
			case "suspended":
				row.Enabled = false
			case "other group":
				membership = uuid.New()
			}
			var mu sync.Mutex
			writes := 0
			endpoint := realm + "/users/" + row.ID.String()
			directory := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				mu.Lock()
				defer mu.Unlock()
				switch {
				case r.Method == "GET" && r.URL.Path == endpoint:
					json.NewEncoder(w).Encode(row)
				case r.Method == "GET" && r.URL.Path == endpoint+"/groups":
					json.NewEncoder(w).Encode([]map[string]string{{"id": membership.String(), "path": groupName(account.Role)}})
				case r.Method == "PUT" && r.URL.Path == endpoint:
					writes++
					var patch map[string]string
					if err := json.NewDecoder(r.Body).Decode(&patch); err != nil || len(patch) != 2 || patch["firstName"] != name || patch["lastName"] != "同学" {
						t.Error("non-name attributes sent")
					}
					switch tc.scenario {
					case "validation":
						w.WriteHeader(400)
						return
					case "unconfirmed":
					default:
						row.First = name
					}
					if tc.scenario == "lost reply" {
						w.WriteHeader(503)
						return
					}
					if tc.scenario == "suspended after write" {
						row.Enabled = false
					}
					w.WriteHeader(204)
				default:
					t.Error("unexpected directory call")
					w.WriteHeader(404)
				}
			}))
			defer directory.Close()
			client := &Client{dir: newDirectory(directory.URL, nil, map[string]uuid.UUID{"student": group})}
			ctx := context.Background()
			result := client.UpdateName(ctx, account, name)
			if !errors.Is(result, tc.failure) {
				t.Fatalf("got %v, expected %v", result, tc.failure)
			}
			if tc.scenario == "lost reply" {
				if err := client.UpdateName(ctx, account, name); err != nil {
					t.Fatal(err)
				}
			}
			if tc.scenario == "already done" {
				if _, err := client.NameCurrent(ctx, account, name, false); !errors.Is(err, ErrMismatch) {
					t.Fatal("adopted untracked external profile")
				}
			}
			mu.Lock()
			defer mu.Unlock()
			if writes != tc.writes || !slices.Equal(row.Actions, []string{"UPDATE_PASSWORD"}) {
				t.Fatal("unintended write", writes)
			}
		})
	}
}

func TestPersonalNameDistinguishesLabelsAndHandles(t *testing.T) {
	account := Target{Username: "student-01", Role: "student"}
	for _, name := range []string{"", " ", "同学", "老师", "123456 同学", "student-01", "Student-01 同学", "@student-01 同学", "学\n号", "张@校"} {
		if ValidCorrection(account, name) {
			t.Errorf("accepted %q", name)
		}
	}
	for _, name := range []string{"李明", "林清 同学", "María L.", "Nguyễn", "钱·王"} {
		if !ValidCorrection(account, name) {
			t.Errorf("rejected %q", name)
		}
	}
}
