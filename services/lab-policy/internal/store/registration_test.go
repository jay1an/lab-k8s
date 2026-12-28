package store_test

import (
	"context"
	"errors"
	"sync"
	"testing"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5/pgconn"

	"lab.internal/lab-policy/internal/store"
)

func TestRegistrationRollbackOnFinalWriteFailure(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	actor, owner := uuid.New(), uuid.New()
	if err := st.BootstrapAdmin(ctx, actor, "operator"); err != nil {
		t.Fatal(err)
	}
	m, err := st.NewRegistration(ctx, store.Registration{
		RequestID: uuid.New(), Actor: actor, Username: "2026100299", Role: "student", Profile: "starter",
	})
	if err != nil {
		t.Fatal(err)
	}
	m.IDP = uuid.New()
	if err := st.RecordDirectoryID(ctx, m.RequestID, m.IDP); err != nil {
		t.Fatal(err)
	}
	if err := st.ActivateRegistration(ctx, m, actor); err != nil {
		t.Fatal(err)
	}
	// Fail the final audit insert in this disposable schema, after both
	// account setup and disk scheduling have run.
	constraint := "ALTER TABLE audit_events ADD CONSTRAINT interrupt_link CHECK (action <> 'member.link' OR subject_id <> '" + owner.String() + "')"
	if _, err := st.Pool().Exec(ctx, constraint); err != nil {
		t.Fatal(err)
	}
	recoverWrites := func() {
		if _, err := st.Pool().Exec(ctx, "ALTER TABLE audit_events DROP CONSTRAINT IF EXISTS interrupt_link"); err != nil {
			t.Error(err)
		}
	}
	t.Cleanup(recoverWrites)
	var pg *pgconn.PgError
	err = st.LinkMember(ctx, m.Binding, owner, m.Username, true, time.Now())
	if !errors.As(err, &pg) || pg.ConstraintName != "interrupt_link" {
		t.Fatal("did not reach the final audit write", err)
	}
	var rows int
	err = st.Pool().QueryRow(ctx, `SELECT (SELECT count(*) FROM subjects WHERE coder_user_id=$1)
		+ (SELECT count(*) FROM member_registrations WHERE coder_user_id=$1)
		+ (SELECT count(*) FROM storage_tasks WHERE coder_user_id=$1)
		+ (SELECT count(*) FROM student_enrollments WHERE owner_id=$1)
		+ (SELECT count(*) FROM home_identities WHERE owner_id=$1)`, owner).Scan(&rows)
	if err != nil || rows != 0 {
		t.Fatal("partial setup survived rollback", rows, err)
	}
	if allowed, err := st.MemberEligible(ctx, m); err != nil || !allowed {
		t.Fatal("registered account no longer recoverable", err)
	}
	recoverWrites()
	if err = st.LinkMember(ctx, m.Binding, owner, m.Username, true, time.Now()); err != nil {
		t.Fatal("retry failed", err)
	}
}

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
			// R77 could already have a local row from an earlier browser
			// request. All other cases start without one.
			if scenario == "teacher" {
				if _, err := st.EnsureSubject(ctx, owner, m.Username, ""); err != nil {
					t.Fatal(err)
				}
			}
			if _, err := st.LinkedSubject(ctx, m.Binding, owner, m.Username); !errors.Is(err, store.ErrNotFound) {
				t.Fatal("unlinked member found", err)
			}
			var wg sync.WaitGroup
			for range 8 {
				wg.Add(1)
				go func() {
					defer wg.Done()
					if err := link(m.Binding, owner, m.Username); err != nil {
						t.Error(err)
					}
				}()
			}
			wg.Wait()
			if sub, err := st.LinkedSubject(ctx, m.Binding, owner, m.Username); err != nil || sub.DisplayName != m.Name {
				t.Fatal("linked subject missing", err)
			}
			if _, err := st.LinkedSubject(ctx, uuid.New(), owner, m.Username); !errors.Is(err, store.ErrNotFound) {
				t.Fatal("unrelated binding accepted", err)
			}
			if !errors.Is(link(m.Binding, uuid.New(), m.Username), store.ErrConflict) {
				t.Fatal("rebound to a different Coder account")
			}
			if sub, err := st.EnsureSubject(ctx, owner, m.Username, ""); err != nil || sub.DisplayName != m.Name {
				t.Fatal("display name lost")
			}
			if details, err := st.AccountDetails(ctx, owner); err != nil || details.RegisteredRole != m.Role {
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
			if ok, err := st.MemberEligible(ctx, m); err != nil || ok {
				t.Fatal("administrator password reset allowed")
			}
		})
	}
}
