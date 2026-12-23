package store

import (
	"context"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
	"lab.internal/lab-policy/internal/model"
)

// ReadyForUse describes the current binding, not just whether a user
// once belonged to the group. The Runtime independently checks PVC and PV.
func (r *ExchangeRecord) ReadyForUse() bool {
	return r != nil && r.IdentityActive && r.GroupPresent && r.Enabled &&
		!r.ManualRevoked && r.Phase == "ready" && r.Generation > 0 &&
		exchangeStorageRE.MatchString(r.StorageID) && r.Claim == exchangeClaim(r.StorageID) &&
		r.Namespace == model.NamespaceFor(r.CoderUUID) && exchangeUUIDRE.MatchString(r.PVCUID) &&
		r.VolumeHandle == "pvc-"+r.PVCUID
}

func trainingExchange(ctx context.Context, tx pgx.Tx, owner uuid.UUID, uid int) (*model.TrainingExchangeRef, error) {
	r, err := scanExchangeRecord(tx.QueryRow(ctx, `SELECT `+exchangeCols+` FROM exchange_bindings WHERE coder_user_id=$1`, owner))
	if err != nil || !r.ReadyForUse() || r.PosixUID != uid || r.CoderUUID != owner {
		return nil, err
	}
	return &model.TrainingExchangeRef{
		StorageID: r.StorageID, Generation: r.Generation, PVCUID: r.PVCUID, VolumeHandle: r.VolumeHandle,
	}, nil
}

func exchangeStillAllowed(ctx context.Context, tx pgx.Tx, p *model.TrainingPlan, scope TrainingScope) (bool, error) {
	if !p.Spec.UsesExchange() {
		return p.Exchange == nil, nil
	}
	if !scope.ExchangeEnabled || p.Exchange == nil {
		return false, nil
	}
	current, err := trainingExchange(ctx, tx, p.Owner, p.UID)
	return current != nil && *current == *p.Exchange, err
}
