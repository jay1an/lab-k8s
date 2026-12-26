package controller

import (
	"context"
	"fmt"
	"time"

	"lab.example.org/lab-runtime/internal/policy"
)

const namespaceHeartbeat = 30 * time.Second

type namespaceReceipt struct {
	status policy.NamespaceStatus
	at     time.Time
}

// Every pass still verifies projections and reports workload observations.
// Only an identical, acknowledged healthy namespace may wait for a heartbeat.
// The receipt is local to this leader and expires if its owner leaves the pass.
func (c *Controller) reportNamespaces(ctx context.Context, users []policy.User, statuses []policy.NamespaceStatus) error {
	now := c.now()
	ready := make(map[string]bool, len(users))
	for _, user := range users {
		ready[user.UserID] = user.NamespaceReady
	}
	next := make(map[string]namespaceReceipt, len(statuses))
	var pending []policy.NamespaceStatus
	for _, row := range statuses {
		if row.Ready && row.Applied == 0 {
			// Kubernetes has a newer revision. We did not verify this one.
			continue
		}
		last, ok := c.namespaceReports[row.UserID]
		if ok && ready[row.UserID] && last.status == row && !now.Before(last.at) && now.Sub(last.at) < namespaceHeartbeat {
			next[row.UserID] = last
			continue
		}
		pending = append(pending, row)
	}

	// Discard old receipts before sending. If an acknowledgement is lost,
	// even a change back to an earlier value must be reported on the next pass.
	c.namespaceReports = next
	if len(pending) == 0 {
		return nil
	}
	ack, err := c.Policy.ReportNamespaces(ctx, pending)
	if err != nil {
		return fmt.Errorf("report namespace status: %w", err)
	}
	if ack.Rejected != 0 || ack.Accepted != len(pending) {
		return fmt.Errorf("policy accepted %d of %d namespace updates, rejected %d", ack.Accepted, len(pending), ack.Rejected)
	}
	for _, row := range pending {
		if row.Ready && row.Message == "" {
			next[row.UserID] = namespaceReceipt{status: row, at: now}
		}
	}
	return nil
}
