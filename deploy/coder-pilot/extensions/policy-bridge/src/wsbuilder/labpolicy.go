package wsbuilder

import (
	"context"

	"github.com/google/uuid"

	"github.com/coder/coder/v2/coderd/database"
)

// PolicyGate is the server-side admission boundary for workspace builds. It is
// installed once at startup; a nil gate disables enforcement, which is only
// acceptable in a deployment that deliberately runs without the policy service.
type PolicyGate interface {
	// Admit is called inside the build transaction, after the effective
	// parameters are resolved, and must reserve capacity or return a
	// BuildError. It must be idempotent on intentID.
	Admit(ctx context.Context, store database.Store, ws database.Workspace,
		trans database.WorkspaceTransition, intentID uuid.UUID,
		params []database.WorkspaceBuildParameter) error
	// Complete runs after the build row is committed. It promotes the
	// reservation to usage and records the workspace binding. Failures are
	// logged, not fatal: the reservation sweeper reconciles them.
	Complete(ctx context.Context, ws database.Workspace, build database.WorkspaceBuild,
		intentID uuid.UUID, params []database.WorkspaceBuildParameter)
	// Abandon releases a reservation whose build will not be created.
	Abandon(ctx context.Context, ws database.Workspace, intentID uuid.UUID)
}

var defaultPolicyGate PolicyGate

// SetPolicyGate installs the process-wide gate. It is called once from coderd
// startup and is not safe to change while builds are running.
func SetPolicyGate(g PolicyGate) { defaultPolicyGate = g }

// policyIntent derives a stable id for one build intent. ReadModifyUpdate may
// retry buildTx, so the id must not change between attempts.
func (b *Builder) policyIntent() uuid.UUID {
	return uuid.NewSHA1(uuid.NameSpaceOID, []byte(b.workspace.ID.String()+"|"+string(b.trans)))
}

// admitWithPolicy runs the gate for capacity-consuming transitions only.
// Stopping or deleting a workspace must never be blocked by quota.
func (b *Builder) admitWithPolicy() error {
	if defaultPolicyGate == nil {
		return nil
	}
	switch b.trans {
	case database.WorkspaceTransitionStart, database.WorkspaceTransitionUpdate:
	default:
		return nil
	}
	names, values, err := b.getParameters()
	if err != nil {
		return err
	}
	params := make([]database.WorkspaceBuildParameter, 0, len(names))
	for i, name := range names {
		params = append(params, database.WorkspaceBuildParameter{Name: name, Value: values[i]})
	}
	return defaultPolicyGate.Admit(b.ctx, b.store, b.workspace, b.trans, b.policyIntent(), params)
}

// completePolicy is called after a successful build transaction.
func (b *Builder) completePolicy(build *database.WorkspaceBuild) {
	if defaultPolicyGate == nil || build == nil {
		return
	}
	switch b.trans {
	case database.WorkspaceTransitionStart, database.WorkspaceTransitionUpdate:
	default:
		return
	}
	names, values, err := b.getParameters()
	if err != nil {
		return
	}
	params := make([]database.WorkspaceBuildParameter, 0, len(names))
	for i, name := range names {
		params = append(params, database.WorkspaceBuildParameter{Name: name, Value: values[i]})
	}
	defaultPolicyGate.Complete(context.WithoutCancel(b.ctx), b.workspace, *build, b.policyIntent(), params)
}
