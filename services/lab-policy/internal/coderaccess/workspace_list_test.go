package coderaccess

import (
	"context"
	"errors"
	"strings"
	"testing"

	"github.com/google/uuid"
)

func TestPageBuildsAreOwnedCompleteAndInternal(t *testing.T) {
	for _, tc := range []struct {
		name          string
		reject, proof bool
	}{
		{"matched", false, true}, {"legacy", false, false}, {"foreign", true, false},
		{"wrong workspace", true, false}, {"duplicate", true, false}, {"missing", true, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			row := workspaceJSON(wsID, ownerID, "cpu", "running", nil)
			latest := row["latest_build"].(map[string]any)
			latest["workspace_id"] = wsID
			latest["workspace_owner_id"] = ownerID
			latest["template_version_id"] = uuid.NewString()
			rows := []map[string]any{row, workspaceJSON(otherWS, otherID, "foreign", "running", nil)}
			switch tc.name {
			case "legacy":
				delete(latest, "workspace_id")
			case "foreign":
				latest["workspace_owner_id"] = otherID
			case "wrong workspace":
				latest["workspace_id"] = otherWS
			case "duplicate":
				rows = append(rows, row)
			case "missing":
				delete(row, "id")
			}
			client, server := newTestClient(t, &fakeCoder{owner: "alice", count: len(rows), workspaces: rows})
			defer server.Close()
			raw, builds, err := client.ListOwnWithBuilds(context.Background(), uuid.MustParse(ownerID), 20, "")
			if tc.reject {
				if !errors.Is(err, ErrUpstream) || raw != nil || builds != nil {
					t.Fatalf("accepted conflicting identity: %v", err)
				}
				return
			}
			build, ok := builds[uuid.MustParse(wsID)]
			if err != nil || ok != tc.proof || (ok && build.BuildID.String() != latest["id"]) {
				t.Fatal("wrong proof", err)
			}
			if _, foreign := builds[uuid.MustParse(otherWS)]; foreign {
				t.Fatal("foreign build attached")
			}
			for _, data := range []string{latest["id"].(string), latest["template_version_id"].(string), otherWS, otherID} {
				if strings.Contains(string(raw), data) {
					t.Fatal("internal build or foreign row sent to public DTO")
				}
			}
		})
	}
}
