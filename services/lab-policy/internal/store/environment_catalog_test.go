package store_test

import (
	"context"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

// A list must not hold a connection while waiting for a second one. This
// also models every other connection being occupied by simultaneous users.
func TestEnvironmentCatalogWithOneConnection(t *testing.T) {
	st := newStore(t)
	ctx := t.Context()
	now := time.Now().UTC().Truncate(time.Microsecond)
	for _, envID := range []string{"alpha-env", "other-env", "empty-env"} {
		if _, err := st.CreateEnvironment(ctx, envID, "Synthetic", "cpu-dev", "", now); err != nil {
			t.Fatal(err)
		}
	}
	tpl, version := uuid.New(), uuid.New()
	for i, status := range []string{"published", "draft", "published"} {
		label := []string{"older", "pending", "newer"}[i]
		_, err := st.CreateEnvironmentVersion(ctx, "alpha-env", model.EnvironmentVersion{
			VersionID: uuid.New(), Status: status, VersionLabel: label,
			CoderTemplateID: &tpl, CoderTemplateVersionID: &version,
			CreationOptions: []model.CreationOption{{Pool: model.PoolCPU, TemplateSlug: "lab-cpu-small"}},
			AgentVersions:   map[string]string{"fixture": "1"},
		}, now.Add(time.Duration(i)*time.Second))
		if err != nil {
			t.Fatal(err)
		}
	}
	dsn := st.Pool().Config().ConnString()
	sep := " "
	if strings.HasPrefix(dsn, "postgres://") || strings.HasPrefix(dsn, "postgresql://") {
		sep = "&"
	} // testdb adds search_path
	reader, err := store.OpenReadOnly(ctx, dsn+sep+"pool_max_conns=1")
	if err != nil {
		t.Fatal(err)
	}
	defer reader.Close()
	ctx, cancel := context.WithTimeout(ctx, 2*time.Second)
	defer cancel()
	before := reader.Pool().Stat().AcquireCount()
	catalog, err := reader.ListEnvironments(ctx, false)
	if err != nil {
		t.Fatal(err)
	}
	if used := reader.Pool().Stat().AcquireCount() - before; used != 1 {
		t.Errorf("acquired %d connections for one read", used)
	}
	byID := map[string]model.Environment{}
	for _, e := range catalog {
		byID[e.EnvironmentID] = e
	}
	visible := byID["alpha-env"].Versions
	if len(visible) != 2 || visible[0].VersionLabel != "older" || visible[1].VersionLabel != "newer" {
		t.Fatalf("published versions not isolated and ordered: %v", visible)
	}
	if empty := byID["empty-env"].Versions; empty == nil || len(empty) != 0 {
		t.Fatal("empty catalog must use []")
	}
	admin, err := reader.GetEnvironment(ctx, "alpha-env", true)
	if err != nil || len(admin.Versions) != 3 {
		t.Fatalf("admin versions missing: %v", err)
	}
	draft := admin.Versions[1]
	if draft.VersionLabel != "pending" || draft.CoderTemplateID == nil || *draft.CoderTemplateID != tpl ||
		draft.CoderTemplateVersionID == nil || *draft.CoderTemplateVersionID != version || draft.PublishedAt != nil ||
		len(draft.CreationOptions) != 1 || draft.AgentVersions["fixture"] != "1" {
		t.Fatalf("invalid draft: %+v", draft)
	}
	if _, err := reader.GetEnvironment(ctx, "missing", false); err != store.ErrNotFound {
		t.Fatalf("missing row: %v", err)
	}
}
