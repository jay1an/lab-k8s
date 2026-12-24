package store_test

import (
	"context"
	"errors"
	"sync"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/store"
)

func TestRegistrationFirstLogin(t *testing.T) {
	for _, scenario := range []string{"student", "teacher", "former-operator", "paused"} {
		t.Run(scenario, func(t *testing.T) {
			st := newStore(t)
			ctx := context.Background()
			actor, owner := uuid.New(), uuid.New()
			if err := st.BootstrapAdmin(ctx, actor, "operator"); err != nil {
				t.Fatal(err)
			}
			rec := store.Registration{RequestID: uuid.New(), Username: "student-25", Name: "李琳", Actor: actor, Role: "student", Profile: "starter"}
			if scenario == "teacher" {
				rec.Role = "teacher"
				rec.Profile = "none"
			}
			m, err := st.NewRegistration(ctx, rec)
			if err != nil {
				t.Fatal(err)
			}
			m.IDP = uuid.New()
			if err := st.RecordDirectoryID(ctx, m.RequestID, m.IDP); err != nil {
				t.Fatal(err)
			}
			if err := st.LinkMember(ctx, m.Binding, owner, m.Username, true, time.Now()); !errors.Is(err, store.ErrConflict) {
				t.Fatal("inactive identity linked")
			}
			if err := st.ActivateRegistration(ctx, m, actor); err != nil {
				t.Fatal(err)
			}
			if scenario == "former-operator" {
				if _, err := st.Pool().Exec(ctx, "DELETE FROM platform_admins WHERE coder_user_id=$1", actor); err != nil {
					t.Fatal(err)
				}
			}
			link := func(ref, id uuid.UUID, name string) error {
				return st.LinkMember(ctx, ref, id, name, scenario != "paused", time.Now())
			}
			if !errors.Is(link(uuid.New(), owner, m.Username), store.ErrConflict) ||
				!errors.Is(link(m.Binding, owner, "other"), store.ErrConflict) {
				t.Fatal("binding mismatch accepted")
			}
			var wg sync.WaitGroup
			for range 8 {
				wg.Add(1)
				go func() {
					defer wg.Done()
					if _, err := st.EnsureSubject(ctx, owner, m.Username, ""); err != nil {
						t.Error(err)
						return
					}
					if err := link(m.Binding, owner, m.Username); err != nil {
						t.Error(err)
					}
				}()
			}
			wg.Wait()
			if !errors.Is(link(m.Binding, uuid.New(), m.Username), store.ErrConflict) {
				t.Fatal("rebound to a different Coder account")
			}
			if sub, err := st.EnsureSubject(ctx, owner, m.Username, ""); err != nil || sub.DisplayName != m.Name {
				t.Fatal("display name lost")
			}
			if role, err := st.RegisteredRole(ctx, owner); err != nil || role != m.Role {
				t.Fatal("role lost")
			}
			var linked, tasks int
			err = st.Pool().QueryRow(ctx, `SELECT (SELECT count(*) FROM audit_events WHERE action='member.link' AND subject_id=$1),
                (SELECT count(*) FROM storage_tasks WHERE coder_user_id=$1)`, owner).Scan(&linked, &tasks)
			expected := 0
			if scenario == "student" {
				expected = 1
			}
			if err != nil || linked != 1 || tasks != expected {
				t.Fatal("link/task counts", linked, tasks, err)
			}
			if err := st.BootstrapAdmin(ctx, owner, m.Username); err != nil {
				t.Fatal(err)
			}
			if ok, err := st.ResetEligible(ctx, m); err != nil || ok {
				t.Fatal("administrator password reset allowed")
			}
		})
	}
}
