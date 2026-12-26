package store_test

import (
	"errors"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/store"
)

func TestMemberNameRecoveryAndFirstLogin(t *testing.T) {
	st, ctx := newStore(t), t.Context()
	actor, owner := uuid.New(), uuid.New()
	must := func(err error) {
		t.Helper()
		if err != nil {
			t.Fatal(err)
		}
	}
	must(st.BootstrapAdmin(ctx, actor, "operator"))
	create := store.Registration{RequestID: uuid.New(), Actor: actor, Username: "2026100299", Role: "student", Profile: "none"}
	m, err := st.NewRegistration(ctx, create)
	must(err)
	m.IDP = uuid.New()
	must(st.RecordDirectoryID(ctx, m.RequestID, m.IDP))
	must(st.ActivateRegistration(ctx, m, actor))
	read := func() store.Registration {
		t.Helper()
		current, e := st.Registration(ctx, create.Username)
		must(e)
		return current
	}
	edit := store.MemberNameChange{Actor: actor, Member: read(), Name: "林语"}
	if edit.Member.NameRevision != 1 {
		t.Fatal("initial revision")
	}
	conflict := func(op store.MemberNameChange, step store.NameStep) {
		t.Helper()
		if err := st.RecordNameChange(ctx, op, step); !errors.Is(err, store.ErrConflict) {
			t.Fatalf("expected stale edit: %v", err)
		}
	}
	conflict(edit, store.NameConfirmed)
	wrong := edit
	wrong.Actor = uuid.New()
	conflict(wrong, store.NameRequested)
	must(st.RecordNameChange(ctx, edit, store.NameRequested))
	must(st.RecordNameChange(ctx, edit, store.NameRequested))
	wrong = edit
	wrong.Name = "林羽"
	conflict(wrong, store.NameRequested)
	conflict(wrong, store.NameConfirmed)
	conflict(wrong, store.NameRejected)
	if v := read(); v.PendingName != edit.Name || v.Name != "" {
		t.Fatal("unverified name visible")
	}
	// A first portal visit between checkpoint and readback must not create a
	// second subject, invalidate the change or publish an unverified value.
	must(st.LinkMember(ctx, m.Binding, owner, m.Username, true, time.Now()))
	checkSubject := func(name string) {
		t.Helper()
		sub, e := st.LinkedSubject(ctx, m.Binding, owner, m.Username)
		must(e)
		if sub.DisplayName != name {
			t.Fatalf("unexpected name at first link: %q", sub.DisplayName)
		}
	}
	checkSubject("")
	exec := func(q string) { t.Helper(); _, e := st.Pool().Exec(ctx, q); must(e) }
	exec(`ALTER TABLE audit_events ADD CONSTRAINT fail_name_log CHECK(action<>'member.name.updated')`)
	if err := st.RecordNameChange(ctx, edit, store.NameConfirmed); err == nil {
		t.Fatal("ignored audit error")
	}
	checkSubject("")
	if v := read(); v.Name != "" || v.PendingName != edit.Name || v.NameRevision != 1 {
		t.Fatal("lost retry checkpoint")
	}
	exec(`ALTER TABLE audit_events DROP CONSTRAINT fail_name_log`)
	must(st.RecordNameChange(ctx, edit, store.NameConfirmed))
	checkSubject("林语")
	changed := read()
	if !changed.SameRequest(create) || changed.NameRevision != 2 || changed.PendingName != "" || changed.Owner != owner || changed.Name != "林语" {
		t.Fatal("name update damaged original registration")
	}
	conflict(edit, store.NameConfirmed)
	conflict(edit, store.NameRequested)
	edit.Member = changed
	edit.Name = "林宇"
	must(st.RecordNameChange(ctx, edit, store.NameRequested))
	must(st.RecordNameChange(ctx, edit, store.NameRejected))
	if v := read(); v.PendingName != "" || v.NameRevision != 2 || v.Name != "林语" {
		t.Fatal("definitive rejection left pending update")
	}
	must(st.RecordNameChange(ctx, edit, store.NameRequested))
	must(st.RecordNameChange(ctx, edit, store.NameConfirmed))
	checkSubject(edit.Name)
	if v := read(); !v.SameRequest(create) || v.NameRevision != 3 || v.CreationName() != "" {
		t.Fatal("creation replay drift")
	}
	var requests, updates, rejected int
	must(st.Pool().QueryRow(ctx, `SELECT count(*) FILTER(WHERE action='member.name.request'),
        count(*) FILTER(WHERE action='member.name.updated'), count(*) FILTER(WHERE action='member.name.rejected')
        FROM audit_events WHERE resource_id=$1`, m.RequestID.String()).Scan(&requests, &updates, &rejected))
	if requests != 3 || updates != 2 || rejected != 1 {
		t.Fatal(requests, updates, rejected)
	}

	var redacted bool
	must(st.Pool().QueryRow(ctx, `SELECT bool_and(old_state IS NULL AND new_state::jsonb IN
        ('{"revision":1}'::jsonb, '{"revision":2}'::jsonb, '{"revision":3}'::jsonb))
        FROM audit_events WHERE resource_id=$1 AND action LIKE 'member.name.%'`, m.RequestID.String()).Scan(&redacted))
	if !redacted {
		t.Fatal("unexpected internal profile audit payload")
	}

	plans, err := st.Services(ctx)
	must(err)
	graduate := func() error {
		return st.EditServices(ctx, m.RequestID, actor, plans[0].Revision, m.Username, "graduate", nil)
	}
	unlock, err := st.IdempotencyLock(ctx, store.MemberLock(m.Username))
	must(err)
	defer unlock()
	if err := graduate(); err == nil {
		t.Fatal("graduation raced a profile update")
	}
	unlock()
	must(graduate())
	edit.Member = read()
	edit.Name = "另一个名字"
	conflict(edit, store.NameRequested)
}
