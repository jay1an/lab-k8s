package httpapi_test

import (
	"encoding/json"
	"net/http"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
)

func TestRuntimeStatusBatch(t *testing.T) {
	e := newEnv(t)
	ctx := t.Context()
	member := func(name string) model.NamespaceStatusRow {
		owner := uuid.New()
		if _, err := e.st.EnsureSubject(ctx, owner, name, ""); err != nil {
			t.Fatal(err)
		}
		return model.NamespaceStatusRow{CoderUserID: owner, Namespace: model.NamespaceFor(owner), Ready: true, Applied: 5, Revision: 1}
	}
	report := func(accepted int, rows ...model.NamespaceStatusRow) {
		t.Helper()
		before := e.st.Pool().Stat().AcquireCount()
		status, raw := e.serviceDo(t, http.MethodPost, "/internal/v1/runtime/namespaces", runtimeToken, map[string]any{
			"kind": "NamespaceStatusReport", "api_version": "lab.internal/v1", "reported_at": time.Now().UTC(), "statuses": rows,
		})
		var ack struct{ Accepted, Rejected int }
		if status != http.StatusAccepted || json.Unmarshal(raw, &ack) != nil || ack.Accepted != accepted || ack.Rejected != len(rows)-accepted {
			t.Fatalf("status %d, ack %s, want %d/%d", status, raw, accepted, len(rows)-accepted)
		}
		if used := e.st.Pool().Stat().AcquireCount() - before; used > 1 {
			t.Fatalf("acquired %d connections for %d rows", used, len(rows))
		}
	}
	ready := func(row model.NamespaceStatusRow, want bool) {
		t.Helper()
		if got, err := e.st.NamespaceReady(ctx, row.CoderUserID); err != nil || got != want {
			t.Fatalf("ready=%v want %v: %v", got, want, err)
		}
	}
	a, b := member("first"), member("second")
	paused := a
	paused.Revision = 2
	paused.Suspended = true
	paused.Message = "waiting"
	wrong := b
	wrong.Namespace = a.Namespace
	missing := b
	missing.CoderUserID = uuid.New()
	missing.Namespace = model.NamespaceFor(missing.CoderUserID)
	report(2, paused, b, wrong, missing)
	ready(a, false)
	ready(b, true)

	// One delayed success must not overwrite any fields of the suspension.
	failed := b
	failed.Ready = false
	report(1, a, failed)
	ready(a, false)
	ready(b, false)
	var message string
	var revision int64
	err := e.st.Pool().QueryRow(ctx,
		"SELECT revision,message FROM namespace_status WHERE coder_user_id=$1", a.CoderUserID).Scan(&revision, &message)
	if err != nil || revision != 2 || message != "waiting" {
		t.Fatalf("changed suspension: %d %q %v", revision, message, err)
	}
	// Same-revision recovery is valid. A repeated batch is idempotent.
	a.Revision = 3
	report(2, a, b)
	report(2, a, b)
	ready(a, true)
	ready(b, true)
	report(2, b, paused, a)
	report(2, a, paused, b)
	ready(a, true)
	bad := b
	bad.Message = "invalid\x00detail"
	bad.Ready = false
	report(0, wrong, missing, bad)
	ready(b, true)
	report(0)
}
