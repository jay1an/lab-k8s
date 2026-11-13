package store

import (
	"context"
	"errors"
	"fmt"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
)

// DecisionResult is the read-only answer for W3 admission.
type DecisionResult struct {
	Allow       bool
	Code        model.Code
	Reason      string
	DecisionID  uuid.UUID
	Constraints Constraints
}

// Constraints is what W3 must project for this object.
type Constraints struct {
	VolumeClaims     []string       `json:"volume_claims"`
	StorageClasses   []string       `json:"storage_classes"`
	GPUModels        []string       `json:"gpu_models"`
	Pools            []model.PoolID `json:"pools"`
	MaxCPUMillicores int64          `json:"max_cpu_millicores"`
	MaxMemoryBytes   int64          `json:"max_memory_bytes"`
	MaxGPU           int            `json:"max_gpu"`
	ScratchMaxBytes  int64          `json:"scratch_max_bytes"`
}

// DecideInput is one webhook question. It must never write.
type DecideInput struct {
	SubjectID     uuid.UUID
	WorkspaceID   uuid.UUID
	Namespace     string
	Pool          model.PoolID
	CPUMillicores int64
	MemoryBytes   int64
	GPUs          int
	Now           time.Time
}

// Decide answers an admission question without side effects: it does not
// reserve, commit or touch a grant. Repeated Deployment/ReplicaSet/Pod checks
// therefore cost nothing.
func (s *PG) Decide(ctx context.Context, in DecideInput) (*DecisionResult, error) {
	dec := &DecisionResult{DecisionID: uuid.New()}
	sub, err := s.GetSubject(ctx, in.SubjectID)
	if errors.Is(err, ErrNotFound) {
		dec.Reason = "subject is not managed by the lab platform"
		dec.Code = model.CodeAccessDenied
		return dec, nil
	}
	if err != nil {
		return nil, err
	}
	acct, err := s.GetAccount(ctx, in.SubjectID)
	if err != nil {
		return nil, err
	}
	home, err := s.GetHome(ctx, in.SubjectID)
	if err != nil {
		return nil, err
	}
	if sub.Status != model.AccountActive {
		dec.Code, dec.Reason = model.CodeAccessDenied, "the account is suspended"
		return dec, nil
	}
	if in.Namespace != "" && in.Namespace != model.NamespaceFor(in.SubjectID) {
		dec.Code, dec.Reason = model.CodeAccessDenied, "the namespace does not belong to this user"
		return dec, nil
	}
	ready, err := s.NamespaceReady(ctx, in.SubjectID)
	if err != nil {
		return nil, err
	}
	if !ready {
		dec.Code, dec.Reason = model.CodeAccessDenied, "the user namespace is not projected yet"
		return dec, nil
	}
	if home.Status != model.HomeReady || !home.Configured() {
		dec.Code, dec.Reason = model.CodeHomeNotReady, "the personal home is not ready"
		return dec, nil
	}

	// The workspace binding caps the spec; a Pod may not exceed it.
	var binding *model.WorkspaceBinding
	if in.WorkspaceID != uuid.Nil {
		binding, err = s.LatestBinding(ctx, in.WorkspaceID)
		if err != nil {
			return nil, err
		}
		// A first build has no binding yet: the template helper registers it
		// after the resources exist. Objects created in that window are still
		// capped by the user quota and the namespace ResourceQuota, so a
		// missing binding is not by itself a bypass.
		if binding != nil && (in.CPUMillicores > binding.Spec.CPUMillicores ||
			in.MemoryBytes > binding.Spec.MemoryBytes ||
			int64(in.GPUs) > int64(binding.Spec.GPUStandard+binding.Spec.GPUPremium)) {
			dec.Code, dec.Reason = model.CodeAccessDenied, "the object exceeds the bound workspace spec"
			return dec, nil
		}
	}

	// Effective ceiling = budget + still-valid grants.
	now := in.Now
	grants, err := s.GrantsForSubject(ctx, in.SubjectID)
	if err != nil {
		return nil, err
	}
	effective := *acct
	for _, g := range grants {
		if g.StateAt(now) == model.GrantActive {
			effective = *effective.WithHeadroom(g.MaxSpec)
		}
	}
	req := model.Spec{CPUMillicores: in.CPUMillicores, MemoryBytes: in.MemoryBytes, GPUStandard: in.GPUs}
	// Qualification before quota, matching the admission engine: a tier that
	// needs a grant should be told so, not shown a zero-GPU quota error.
	if engine.TierAllows(sub.Tier, in.Pool) {
		dec.Allow = true
	} else if grantCovers(grants, in.SubjectID, in.Pool, in.WorkspaceID, req, now) {
		dec.Allow = true
	} else {
		dec.Code = model.CodeApprovalRequired
		dec.Reason = "this pool requires an approved grant for the current tier"
		return dec, nil
	}
	need := acct.Usage.AddSpec(req).AddSpec(acct.Reserved.Spec())
	if dim, over := need.Exceeds(effective.Limits); over {
		dec.Code = model.CodeQuotaExceeded
		dec.Reason = fmt.Sprintf("the request would exceed the %s quota", dim)
		return dec, nil
	}

	dec.Constraints = Constraints{
		VolumeClaims:     []string{model.HomeClaim(in.SubjectID), "datasets", "models"},
		Pools:            []model.PoolID{in.Pool},
		MaxCPUMillicores: effective.Limits.CPUMillicoresValue(),
		MaxMemoryBytes:   effective.Limits.MemoryBytesValue(),
		MaxGPU:           int(effective.Limits.GPUValue()),
	}
	return dec, nil
}

func grantCovers(grants []model.Grant, subject uuid.UUID, pool model.PoolID, ws uuid.UUID, req model.Spec, now time.Time) bool {
	for _, g := range grants {
		if ok, _ := g.Covers(subject, pool, req, &ws, now); ok {
			return true
		}
	}
	return false
}

// NamespaceReady reports whether W3 projected this user namespace.
func (s *PG) NamespaceReady(ctx context.Context, id uuid.UUID) (bool, error) {
	var ready bool
	err := s.pool.QueryRow(ctx, `SELECT ready FROM namespace_status WHERE coder_user_id=$1`, id).Scan(&ready)
	if errors.Is(err, pgx.ErrNoRows) {
		return false, nil
	}
	return ready, err
}

// UpsertNamespaceStatus records the W3 projection result.
func (s *PG) UpsertNamespaceStatus(ctx context.Context, st model.NamespaceStatusRow, now time.Time) error {
	_, err := s.pool.Exec(ctx, `INSERT INTO namespace_status
		(coder_user_id, namespace, ready, suspended, applied, revision, message, reported_at)
		VALUES ($1,$2,$3,$4,$5,$6,$7,$8)
		ON CONFLICT (coder_user_id) DO UPDATE SET namespace=$2, ready=$3, suspended=$4,
			applied=$5, revision=GREATEST(namespace_status.revision, $6), message=$7, reported_at=$8`,
		st.CoderUserID, st.Namespace, st.Ready, st.Suspended, st.Applied, st.Revision, st.Message, now)
	return err
}

// LatestBinding returns the newest spec revision for a workspace.
func (s *PG) LatestBinding(ctx context.Context, ws uuid.UUID) (*model.WorkspaceBinding, error) {
	var b model.WorkspaceBinding
	err := s.pool.QueryRow(ctx, `SELECT workspace_id, workspace_name, coder_user_id, template_id,
		template_version_id, namespace, pool_id, cpu_millicores, memory_bytes, gpu_standard, gpu_premium,
		scratch_bytes, reservation_id, build_id, registered_at, spec_revision
		FROM workspace_bindings WHERE workspace_id=$1 ORDER BY spec_revision DESC LIMIT 1`, ws).
		Scan(&b.WorkspaceID, &b.WorkspaceName, &b.CoderUserID, &b.TemplateID, &b.TemplateVersionID,
			&b.Namespace, &b.Pool, &b.Spec.CPUMillicores, &b.Spec.MemoryBytes, &b.Spec.GPUStandard,
			&b.Spec.GPUPremium, &b.Spec.ScratchBytes, &b.ReservationID, &b.BuildID, &b.RegisteredAt,
			&b.SpecRevision)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil
	}
	return &b, err
}
