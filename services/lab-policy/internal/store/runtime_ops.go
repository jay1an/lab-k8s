package store

import (
	"context"
	"errors"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// DesiredStateUser is one user's projection in the batch snapshot.
type HomeProjection struct {
	Claim          string `json:"claim"`
	Volume         string `json:"volume"`
	Ready          bool   `json:"ready"`
	Namespace      string `json:"namespace"`
	HardLimitBytes *int64 `json:"hard_limit_bytes"`
	UsedBytes      *int64 `json:"used_bytes"`
	Enforce        string `json:"enforce"`
}

type DesiredStateUser struct {
	UserID         uuid.UUID           `json:"user_id"`
	Username       string              `json:"username"`
	Status         model.AccountStatus `json:"status"`
	Tier           model.Tier          `json:"tier"`
	Namespace      string              `json:"namespace"`
	OwnerLabel     string              `json:"owner_label"`
	Quota          QuotaProjection     `json:"quota"`
	Home           HomeProjection      `json:"home"`
	Workspaces     []WorkspaceView     `json:"workspaces"`
	Revision       int64               `json:"revision"`
	NamespaceReady bool                `json:"namespace_ready"`
}

// QuotaProjection always carries every dimension. A zero is a real ceiling of
// zero, never an omitted field that would read as unlimited.
type QuotaProjection struct {
	CPUMillicores int64 `json:"cpu_millicores"`
	MemoryBytes   int64 `json:"memory_bytes"`
	GPUTotal      int64 `json:"gpu_total"`
	GPUStandard   int64 `json:"gpu_standard"`
	GPUPremium    int64 `json:"gpu_premium"`
	Pods          int64 `json:"pods"`
	// EphemeralStorage is the system overhead a template needs to schedule at
	// all (image layers, logs). It is not Scratch and must not be zero merely
	// because the user asked for no scratch.
	EphemeralStorage int64 `json:"ephemeral_storage_bytes"`
	ScratchBytes     int64 `json:"scratch_bytes"`
}

// SystemEphemeralBytes is the floor for required node ephemeral storage.
const SystemEphemeralBytes = int64(128) << 20

// WorkspaceView is the minimal workspace projection.
type WorkspaceView struct {
	ID            uuid.UUID    `json:"id"`
	State         string       `json:"state"`
	SpecRevision  int64        `json:"spec_revision"`
	Pool          model.PoolID `json:"pool"`
	Spec          model.Spec   `json:"spec"`
	BuildID       string       `json:"build_id,omitempty"`
	ReservationID string       `json:"reservation_id"`
}

// DesiredState is the batch snapshot W3 projects.
type DesiredState struct {
	Revision int64              `json:"revision"`
	Users    []DesiredStateUser `json:"users"`
}

// DesiredState builds the batch snapshot. Every quota field is present even
// when zero, so an omitted field can never become an unlimited ceiling.
func (s *PG) DesiredStateSnapshot(ctx context.Context) (*DesiredState, error) {
	rows, err := s.pool.Query(ctx, `
		SELECT s.coder_user_id, s.username, s.status, s.tier,
		       b.cpu_millicores, b.memory_bytes, b.gpu_standard, b.gpu_premium,
		       b.max_workspaces, b.scratch_bytes, b.home_bytes, l.revision,
		       h.status, h.hard_limit_bytes, h.used_bytes, h.enforce, h.volume_name,
		       COALESCE(ns.ready, false)
		FROM subjects s
		JOIN budgets b USING (coder_user_id)
		JOIN ledger l USING (coder_user_id)
		JOIN homes h USING (coder_user_id)
		LEFT JOIN namespace_status ns USING (coder_user_id)
		ORDER BY s.created_at`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	ds := &DesiredState{}
	for rows.Next() {
		var u DesiredStateUser
		var homeStatus model.HomeStatus
		var homeLimit, homeUsed *int64
		var enforce, volume string
		var hb model.Budget
		if err := rows.Scan(&u.UserID, &u.Username, &u.Status, &u.Tier,
			&hb.CPUMillicores, &hb.MemoryBytes, &hb.GPUStandard, &hb.GPUPremium, &hb.MaxWorkspaces,
			&hb.ScratchBytes, &hb.HomeBytes, &u.Revision,
			&homeStatus, &homeLimit, &homeUsed, &enforce, &volume, &u.NamespaceReady); err != nil {
			return nil, err
		}
		u.Quota = QuotaProjection{
			CPUMillicores: hb.CPUMillicoresValue(), MemoryBytes: hb.MemoryBytesValue(),
			GPUTotal: hb.GPUValue(), GPUStandard: intOrZero(hb.GPUStandard),
			GPUPremium: intOrZero(hb.GPUPremium), Pods: intOrZero(hb.MaxWorkspaces),
			EphemeralStorage: hb.ScratchBytesValue(),
		}
		u.Namespace = model.NamespaceFor(u.UserID)
		u.OwnerLabel = model.OwnerLabel(u.UserID)
		u.Home = HomeProjection{Claim: model.HomeClaim(u.UserID), Volume: volume,
			Ready:     homeStatus == model.HomeReady && homeLimit != nil && *homeLimit > 0,
			Namespace: model.NamespaceFor(u.UserID), HardLimitBytes: homeLimit, UsedBytes: homeUsed,
			Enforce: enforce}
		if grants, err := s.GrantsForSubject(ctx, u.UserID); err == nil {
			for _, g := range grants {
				if g.StateAt(time.Now().UTC()) == model.GrantActive {
					u.Quota.CPUMillicores += g.MaxSpec.CPUMillicores
					u.Quota.MemoryBytes += g.MaxSpec.MemoryBytes
					u.Quota.GPUStandard += int64(g.MaxSpec.GPUStandard)
					u.Quota.GPUPremium += int64(g.MaxSpec.GPUPremium)
					u.Quota.GPUTotal += int64(g.MaxSpec.GPUStandard + g.MaxSpec.GPUPremium)
					u.Quota.ScratchBytes += g.MaxSpec.ScratchBytes
				}
			}
		}
		ws, err := s.workspaceViews(ctx, u.UserID)
		if err != nil {
			return nil, err
		}
		u.Workspaces = ws
		ds.Users = append(ds.Users, u)
		if u.Revision > ds.Revision {
			ds.Revision = u.Revision
		}
	}
	if err := rows.Err(); err != nil {
		return nil, err
	}
	if ds.Users == nil {
		ds.Users = []DesiredStateUser{}
	}
	return ds, nil
}

func (s *PG) workspaceViews(ctx context.Context, id uuid.UUID) ([]WorkspaceView, error) {
	rows, err := s.pool.Query(ctx, `
		SELECT DISTINCT ON (workspace_id) workspace_id, pool_id, cpu_millicores, memory_bytes,
		       gpu_standard, gpu_premium, scratch_bytes, spec_revision,
		       COALESCE(build_id::text, ''), reservation_id
		FROM workspace_bindings WHERE coder_user_id=$1
		ORDER BY workspace_id, spec_revision DESC`, id)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []WorkspaceView
	for rows.Next() {
		var w WorkspaceView
		if err := rows.Scan(&w.ID, &w.Pool, &w.Spec.CPUMillicores, &w.Spec.MemoryBytes,
			&w.Spec.GPUStandard, &w.Spec.GPUPremium, &w.Spec.ScratchBytes, &w.SpecRevision,
			&w.BuildID, &w.ReservationID); err != nil {
			return nil, err
		}
		w.State = "unknown"
		out = append(out, w)
	}
	if out == nil {
		out = []WorkspaceView{}
	}
	return out, rows.Err()
}

// Observation is one reported object.
type Observation struct {
	WorkspaceID uuid.UUID `json:"workspace_id"`
	CoderUserID uuid.UUID `json:"coder_user_id"`
	Namespace   string    `json:"namespace"`
	Kind        string    `json:"kind"`
	Name        string    `json:"name"`
	ObjectUID   string    `json:"uid"`
	State       string    `json:"state"`
	CPU         int64     `json:"cpu_millicores"`
	Memory      int64     `json:"memory_bytes"`
	GPUStandard int       `json:"gpu_standard"`
	GPUPremium  int       `json:"gpu_premium"`
	Source      string    `json:"source"`
	ObservedAt  time.Time `json:"observed_at"`
}

// RecordObservations stores observations and returns the drifts found. It never
// changes the ledger: observations are evidence, not billing.
func (s *PG) RecordObservations(ctx context.Context, in []Observation) ([]Drift, error) {
	var drifts []Drift
	for _, o := range in {
		if _, err := s.pool.Exec(ctx, `INSERT INTO observations
			(workspace_id, coder_user_id, namespace, kind, name, object_uid, state,
			 cpu_millicores, memory_bytes, gpu_standard, gpu_premium, source, observed_at)
			VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)
			ON CONFLICT (workspace_id, kind, name) DO UPDATE SET
			 coder_user_id=$2, namespace=$3, object_uid=$6, state=$7, cpu_millicores=$8,
			 memory_bytes=$9, gpu_standard=$10, gpu_premium=$11, source=$12, observed_at=$13`,
			o.WorkspaceID, o.CoderUserID, o.Namespace, o.Kind, o.Name, o.ObjectUID, o.State,
			o.CPU, o.Memory, o.GPUStandard, o.GPUPremium, o.Source, o.ObservedAt); err != nil {
			return nil, err
		}
		// A running Pod is the evidence that turns a reservation into usage.
		// This replaces "assume the build row means the Pod runs".
		if o.State == "running" && o.Kind == "pod" {
			var resID uuid.UUID
			err := s.pool.QueryRow(ctx, `SELECT id FROM reservations WHERE workspace_id=$1
				AND state='RESERVED' ORDER BY created_at DESC LIMIT 1`, o.WorkspaceID).Scan(&resID)
			if err == nil {
				_, _ = s.CommitReservation(ctx, resID, uuid.Nil, o.WorkspaceID, o.ObservedAt)
			} else if !errors.Is(err, pgx.ErrNoRows) {
				return nil, err
			}
		}
		// A committed reservation with no running Pod is a drift; a Pod with no
		// committed reservation is worse, and is reported too.
		var committed bool
		if err := s.pool.QueryRow(ctx, `SELECT EXISTS (SELECT 1 FROM reservations
			WHERE workspace_id=$1 AND state='COMMITTED')`, o.WorkspaceID).Scan(&committed); err != nil {
			return nil, err
		}
		switch {
		case o.State == "running" && !committed:
			drifts = append(drifts, Drift{WorkspaceID: o.WorkspaceID, Kind: "object_without_ledger",
				Detail: "a running object has no committed reservation"})
		case o.State == "missing" && committed:
			drifts = append(drifts, Drift{WorkspaceID: o.WorkspaceID, Kind: "ledger_without_object",
				Detail: "the reservation is committed but the object is gone; release is pending"})
		}
	}
	return drifts, nil
}

// RegisterBindingRevision appends a spec revision for a workspace after
// checking that the reservation, owner and spec all agree. A new build may
// legitimately change the spec; it never overwrites history.
func (s *PG) RegisterBindingRevision(ctx context.Context, b model.WorkspaceBinding) (*model.WorkspaceBinding, error) {
	want := model.NamespaceFor(b.CoderUserID)
	if b.Namespace != want {
		return nil, model.NewError(model.CodeAccessDenied,
			"the namespace does not match the server derivation").
			WithDetail("reason", "namespace_mismatch").WithDetail("expected", want)
	}
	if b.OwnerLabel != "" && b.OwnerLabel != model.OwnerLabel(b.CoderUserID) {
		return nil, model.NewError(model.CodeAccessDenied, "the owner label does not match the subject").
			WithDetail("reason", "owner_label_mismatch")
	}
	if b.HomeClaim != "" && b.HomeClaim != model.HomeClaim(b.CoderUserID) {
		return nil, model.NewError(model.CodeAccessDenied, "the home claim does not match the subject").
			WithDetail("reason", "home_claim_mismatch")
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)

	// Replaying the same build must be idempotent, not append a revision.
	if b.BuildID != nil {
		var prev model.WorkspaceBinding
		err := tx.QueryRow(ctx, `SELECT workspace_id, coder_user_id, template_id, template_version_id,
			namespace, pool_id, cpu_millicores, memory_bytes, gpu_standard, gpu_premium, scratch_bytes,
			reservation_id, build_id, registered_at, spec_revision
			FROM workspace_bindings WHERE workspace_id=$1 AND build_id=$2`, b.WorkspaceID, *b.BuildID).
			Scan(&prev.WorkspaceID, &prev.CoderUserID, &prev.TemplateID, &prev.TemplateVersionID,
				&prev.Namespace, &prev.Pool, &prev.Spec.CPUMillicores, &prev.Spec.MemoryBytes,
				&prev.Spec.GPUStandard, &prev.Spec.GPUPremium, &prev.Spec.ScratchBytes,
				&prev.ReservationID, &prev.BuildID, &prev.RegisteredAt, &prev.SpecRevision)
		if err == nil {
			if prev.Spec != b.Spec || prev.CoderUserID != b.CoderUserID {
				return nil, model.NewError(model.CodeConflict,
					"the same build was registered with a different owner or spec").
					WithDetail("reason", "binding_replay_conflict")
			}
			if err := tx.Commit(ctx); err != nil {
				return nil, err
			}
			return &prev, nil
		}
		if !errors.Is(err, pgx.ErrNoRows) {
			return nil, err
		}
	}

	r, err := getReservationTx(ctx, tx, b.ReservationID)
	if errors.Is(err, ErrNotFound) {
		return nil, model.NewError(model.CodeValidationFailed, "the reservation does not exist")
	}
	if err != nil {
		return nil, err
	}
	if r.WorkspaceID != b.WorkspaceID || r.SubjectID != b.CoderUserID {
		return nil, model.NewError(model.CodeAccessDenied,
			"the reservation does not belong to this workspace and subject").
			WithDetail("reason", "reservation_mismatch")
	}
	if !b.Spec.Fits(r.Spec) && !(b.Spec == r.Spec) {
		return nil, model.NewError(model.CodeValidationFailed,
			"the binding spec does not match the reservation").
			WithDetail("reason", "spec_mismatch")
	}

	var next int64
	if err := tx.QueryRow(ctx, `SELECT COALESCE(MAX(spec_revision),0)+1 FROM workspace_bindings
		WHERE workspace_id=$1`, b.WorkspaceID).Scan(&next); err != nil {
		return nil, err
	}
	if _, err := tx.Exec(ctx, `INSERT INTO workspace_bindings (workspace_id, workspace_name,
		coder_user_id, template_id, template_version_id, namespace, pool_id, cpu_millicores,
		memory_bytes, gpu_standard, gpu_premium, scratch_bytes, reservation_id, build_id,
		registered_at, spec_revision, owner_label, home_claim)
		VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18)`,
		b.WorkspaceID, b.WorkspaceName, b.CoderUserID, b.TemplateID, b.TemplateVersionID,
		b.Namespace, b.Pool, b.Spec.CPUMillicores, b.Spec.MemoryBytes, b.Spec.GPUStandard,
		b.Spec.GPUPremium, b.Spec.ScratchBytes, b.ReservationID, b.BuildID, b.RegisteredAt,
		next, model.OwnerLabel(b.CoderUserID), model.HomeClaim(b.CoderUserID)); err != nil {
		return nil, err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "binding.register", ActorID: uuid.Nil, SubjectID: &b.CoderUserID,
		ResourceType: "workspace_binding", ResourceID: b.WorkspaceID.String(), Decision: "info",
		NewState:    map[string]any{"namespace": b.Namespace, "spec": b.Spec, "spec_revision": next},
		WorkspaceID: &b.WorkspaceID, OccurredAt: b.RegisteredAt,
	}); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	b.SpecRevision = next
	b.Namespace = want
	return &b, nil
}

func intOrZero(v *int) int64 {
	if v == nil {
		return 0
	}
	return int64(*v)
}
