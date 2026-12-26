package controller

import (
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/policy"
)

func TestNamespaceReceiptRequiresAcknowledgement(t *testing.T) {
	c, _, lab := projectionFixture(t)
	now := time.Now()
	c.Now = func() time.Time { return now }
	users := lab.state.Users
	for i := range users {
		users[i].NamespaceReady = true
	}
	first, second := users[0], users[1]
	row := func(u policy.User) policy.NamespaceStatus {
		return policy.NamespaceStatus{UserID: u.UserID, Namespace: u.Namespace, Revision: 1, Ready: true, Applied: 7}
	}
	a, b := row(first), row(second)
	check := func(n int, ack *policy.ReportAck, rows ...policy.NamespaceStatus) {
		t.Helper()
		lab.mu.Lock()
		lab.statusReports = nil
		lab.statusAck = ack
		lab.mu.Unlock()
		err := c.reportNamespaces(t.Context(), users, rows)
		if (err != nil) != (ack != nil) {
			t.Fatalf("unexpected acknowledgement error %v", err)
		}
		lab.mu.Lock()
		defer lab.mu.Unlock()
		if len(lab.statusReports) != n {
			t.Fatalf("sent %d, want %d", len(lab.statusReports), n)
		}
	}
	check(2, nil, a, b)
	check(0, nil, a, b)
	// Once a different state is sent the old acknowledgement is invalid,
	// even when the new reply was lost or only partly accepted.
	paused := a
	paused.Suspended = true
	check(1, &policy.ReportAck{Rejected: 1}, paused, b)
	check(1, nil, a, b)
	check(1, nil, paused, b)
	check(0, nil, paused, b)
	a.Revision++
	b.Revision++
	check(2, &policy.ReportAck{Accepted: 1}, a, b)
	check(2, nil, a, b)
	check(0, nil, a, b)

	users[0].NamespaceReady = false
	check(1, nil, a, b)
	users[0].NamespaceReady = true
	failed := a
	failed.Ready = false
	failed.Message = "retry"
	check(1, nil, failed, b)
	check(1, nil, failed, b)
	check(1, nil, a, b)
	check(0, nil, b)
	check(1, nil, a, b) // returning owner
	now = now.Add(-time.Minute)
	check(2, nil, a, b)
	stale := a
	stale.Applied = 0 // skipped because the namespace already has a newer revision
	check(0, nil, stale, b)
	check(1, nil, a, b)
}
