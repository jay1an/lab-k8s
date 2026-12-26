package store

import (
	"context"
	"fmt"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// Read one coherent generation, including changes to membership, reservations
// and grant ownership. Each query finishes before the next one takes the same
// connection. A partial snapshot must never be projected as missing resources.
func (s *PG) DesiredStateSnapshot(ctx context.Context) (*DesiredState, error) {
	tx, err := s.pool.BeginTx(ctx, pgx.TxOptions{AccessMode: pgx.ReadOnly, IsoLevel: pgx.RepeatableRead})
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)

	now := time.Now().UTC()
	r, err := readRuntimeRoster(ctx, tx)
	if err != nil {
		return nil, fmt.Errorf("read runtime accounts: %w", err)
	}
	if len(r.owners) > 0 {
		if err := r.loadGrants(ctx, tx, now); err != nil {
			return nil, fmt.Errorf("read runtime grants: %w", err)
		}
		if err := r.loadWorkspaces(ctx, tx); err != nil {
			return nil, fmt.Errorf("read runtime workspaces: %w", err)
		}
		if err := r.loadSSD(ctx, tx); err != nil {
			return nil, fmt.Errorf("read runtime SSD spaces: %w", err)
		}
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	// A fresh installation has no ledger rows yet. Runtime expects a
	// positive revision even for an explicitly empty roster. The first
	// ledger revision is 1 and a repeat at that revision is valid.
	ds := &DesiredState{Revision: 1, Users: make([]DesiredStateUser, 0, len(r.owners))}
	for _, id := range r.owners {
		a := r.members[id]
		ds.Users = append(ds.Users, a.projection())
		ds.Revision = max(ds.Revision, a.user.Revision, a.exchangeRevision)
	}
	return ds, nil
}

type runtimeRoster struct {
	owners  []uuid.UUID
	members map[uuid.UUID]*runtimeAccount
}

func readRuntimeRoster(ctx context.Context, tx pgx.Tx) (*runtimeRoster, error) {
	rows, err := tx.Query(ctx, runtimeAccounts)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	r := &runtimeRoster{members: make(map[uuid.UUID]*runtimeAccount)}
	for rows.Next() {
		a, err := scanRuntimeAccount(rows)
		if err != nil {
			return nil, err
		}
		id := a.user.UserID
		if _, exists := r.members[id]; exists {
			return nil, fmt.Errorf("duplicate runtime account")
		}
		r.owners = append(r.owners, id)
		r.members[id] = a
	}
	return r, rows.Err()
}

func (r *runtimeRoster) loadGrants(ctx context.Context, tx pgx.Tx, now time.Time) error {
	// A grant may cover multiple live reservations. Count it once. Include
	// holds even after expiry or revocation so running jobs remain visible.
	rows, err := tx.Query(ctx, `
        WITH held AS (
            SELECT DISTINCT subject_id AS owner, grant_id AS held_id
            FROM live_card_holds
            WHERE subject_id=ANY($1::uuid[]) AND grant_id IS NOT NULL
        )
        SELECT `+grantColumns+`, held.held_id IS NOT NULL
        FROM grants
        LEFT JOIN held ON held.held_id=grants.id AND held.owner=grants.subject_id
        WHERE grants.subject_id=ANY($1::uuid[]) AND
            (held.held_id IS NOT NULL OR
             (grants.revoked_at IS NULL AND grants.valid_from <= $2 AND grants.valid_until > $2))`, r.owners, now)
	if err != nil {
		return err
	}
	defer rows.Close()
	for rows.Next() {
		var g model.Grant
		var held bool
		if err := rows.Scan(append(grantFields(&g), &held)...); err != nil {
			return err
		}
		r.members[g.SubjectID].addGrant(g, held, now)
	}
	return rows.Err()
}

func (r *runtimeRoster) loadWorkspaces(ctx context.Context, tx pgx.Tx) error {
	// Pick the latest binding before excluding terminal reservations. An
	// earlier revision must not reappear when the latest one is released.
	// A missing reservation or a past-due RESERVED row still needs observation.
	rows, err := tx.Query(ctx, `
        WITH latest AS (
            SELECT DISTINCT ON (coder_user_id, workspace_id)
                   coder_user_id, workspace_id, pool_id, cpu_millicores, memory_bytes,
                   gpu_standard, gpu_premium, scratch_bytes, spec_revision, build_id, reservation_id
            FROM workspace_bindings WHERE coder_user_id=ANY($1::uuid[])
            ORDER BY coder_user_id, workspace_id, spec_revision DESC
        )
        SELECT w.coder_user_id, w.workspace_id, w.pool_id, w.cpu_millicores, w.memory_bytes,
               w.gpu_standard, w.gpu_premium, w.scratch_bytes, w.spec_revision,
               COALESCE(w.build_id::text, ''), w.reservation_id
        FROM latest w LEFT JOIN reservations r ON r.id=w.reservation_id
        WHERE r.id IS NULL OR r.state NOT IN ('RELEASED','EXPIRED')
        ORDER BY w.coder_user_id, w.workspace_id`, r.owners)
	if err != nil {
		return err
	}
	defer rows.Close()
	for rows.Next() {
		var owner uuid.UUID
		w := WorkspaceView{State: "unknown"}
		if err := rows.Scan(&owner, &w.ID, &w.Pool, &w.Spec.CPUMillicores, &w.Spec.MemoryBytes,
			&w.Spec.GPUStandard, &w.Spec.GPUPremium, &w.Spec.ScratchBytes, &w.SpecRevision,
			&w.BuildID, &w.ReservationID); err != nil {
			return err
		}
		u := &r.members[owner].user
		u.Workspaces = append(u.Workspaces, w)
	}
	return rows.Err()
}

func (r *runtimeRoster) loadSSD(ctx context.Context, tx pgx.Tx) error {
	rows, err := tx.Query(ctx, `
        SELECT s.space_id,s.owner_id,s.status,s.backend_ready,s.binding_ready,
               s.namespace,s.claim,s.pv_name,COALESCE(b.nfs_server,''),s.storage_path,
               s.uid,s.gid,s.project_id,s.desired_bytes,s.effective_bytes,s.revision
        FROM ssd_spaces s LEFT JOIN ssd_backends b USING (backend_id)
        WHERE s.owner_id=ANY($1::uuid[])`, r.owners)
	if err != nil {
		return err
	}
	defer rows.Close()
	for rows.Next() {
		var s SSDProjection
		if err := rows.Scan(&s.SpaceID, &s.OwnerID, &s.Status, &s.BackendReady, &s.BindingReady,
			&s.Namespace, &s.Claim, &s.PV, &s.NFSServer, &s.NFSPath, &s.UID, &s.GID, &s.ProjectID,
			&s.DesiredBytes, &s.CapacityBytes, &s.Revision); err != nil {
			return err
		}
		r.members[s.OwnerID].user.SSD = &s
	}
	return rows.Err()
}
