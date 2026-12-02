package store_test

import (
	"context"
	"testing"

	"github.com/google/uuid"
)

func TestR34JPlanAdminUsesPlatformAdmins(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	u := uuid.New()
	if _, err := st.EnsureSubject(ctx, u, "r34j", ""); err != nil {
		t.Fatal(err)
	}
	readyHome(t, st, u)
	plan, err := st.PlanHomeMigration(ctx, u)
	if err != nil || plan["is_admin"] != false {
		t.Fatalf("initial admin: %v %v", plan, err)
	}
	if err := st.BootstrapAdmin(ctx, u, "r34j"); err != nil {
		t.Fatal(err)
	}
	plan, err = st.PlanHomeMigration(ctx, u)
	if err != nil || plan["is_admin"] != true {
		t.Fatalf("platform admin not reflected: %v %v", plan, err)
	}
}
