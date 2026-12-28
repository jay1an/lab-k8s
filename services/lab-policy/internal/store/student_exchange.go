package store

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"fmt"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
)

// No caller-provided issuer, namespace, NC username, owner or disk name.
// Both the namespace and provider-1 local UID follow the existing R50 contract.
const campusIssuer = "https://idp.lab.apple1ab.site/realms/lab-candidate"

type ExchangeAction struct {
	ServiceLease
	Action     string `json:"action"`
	Generation int64  `json:"generation,omitempty"`
	PVC        string `json:"pvc_uid,omitempty"`
}

type ServiceExchange struct {
	ExchangeBinding
	Phase    string `json:"phase"`
	PVC      string `json:"pvc_uid,omitempty"`
	Retained string `json:"retained_uid,omitempty"`
}

func (s *PG) SyncStudentExchange(ctx context.Context, in ExchangeAction) (*ServiceExchange, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	if err = lockStudentOwner(ctx, tx, in.ID); err != nil {
		return nil, err
	}
	p, err := in.lock(ctx, tx)
	if err != nil {
		return nil, err
	}
	if p.Owner == nil {
		return nil, ErrConflict
	}
	owner := *p.Owner
	var sub, actor uuid.UUID
	var uid int
	var active bool
	err = tx.QueryRow(ctx, `SELECT p.idp_id,p.actor_id,COALESCE(h.uid,0),s.status='active'
        FROM student_services p JOIN subjects s ON s.coder_user_id=p.owner_id
        JOIN homes h ON h.coder_user_id=p.owner_id WHERE p.id=$1`, in.ID).Scan(&sub, &actor, &uid, &active)
	if err != nil {
		return nil, err
	}
	nc := fmt.Sprintf("%x", sha256.Sum256([]byte("1_0_"+sub.String())))
	rec, err := s.exchangeByCoder(ctx, tx, owner)
	if err != nil {
		return nil, err
	}
	view, err := readProjectView(ctx, tx, p)
	if err != nil {
		return nil, err
	}
	enable := view == nil && p.Settings.Exchange && active && p.Retirement == ""
	if rec == nil {
		if in.Action == "read" {
			return nil, nil
		}
		if in.Action != "enable" || !enable || in.Generation != 0 {
			return nil, ErrConflict
		}
		if err = s.exchangeHomeMatches(ctx, tx, owner, uid); err != nil {
			return nil, err
		}
		rid := uuid.New()
		sid := hex.EncodeToString(rid[:])
		_, err = tx.Exec(ctx, `INSERT INTO exchange_bindings(storage_id,coder_user_id,issuer,subject,nc_uid,posix_uid,claim,namespace,
            identity_active,group_present,enabled,generation,phase,capacity_bytes)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,true,true,true,1,'pending',$9)`,
			sid, owner, campusIssuer, sub.String(), nc, uid, exchangeClaim(sid), model.NamespaceFor(owner), ExchangeCapacityBytes)
		if err != nil {
			return nil, err
		}
		rec, err = s.exchangeByStorage(ctx, tx, sid)
		if err != nil {
			return nil, err
		}
	}
	if rec == nil || rec.Subject != sub.String() || rec.NCUID != nc || rec.PosixUID != uid || rec.Issuer != campusIssuer ||
		rec.Claim != exchangeClaim(rec.StorageID) || rec.Namespace != model.NamespaceFor(owner) {
		return nil, ErrConflict
	}
	sid := rec.StorageID
	if err = s.exchangeLock(ctx, tx, sid); err != nil {
		return nil, err
	}
	rec, err = s.exchangeByStorage(ctx, tx, sid)
	if err != nil {
		return nil, err
	}
	if rec == nil || rec.CoderUUID != owner {
		return nil, ErrConflict
	}
	var retained string
	var retainedHandle string
	if err = tx.QueryRow(ctx, `SELECT COALESCE(v.pvc_uid::text,''),COALESCE(v.volume_handle,'')
        FROM exchange_bindings b LEFT JOIN student_exchange_volumes v USING(storage_id)
        WHERE b.storage_id=$1`, sid).Scan(&retained, &retainedHandle); err != nil {
		return nil, err
	}
	if retained != "" && !validExchangeVolume(retained, retainedHandle) {
		return nil, ErrConflict
	}
	if rec.PVCUID != "" || rec.VolumeHandle != "" {
		if retained != "" && retained != rec.PVCUID || !validExchangeVolume(rec.PVCUID, rec.VolumeHandle) {
			return nil, ErrConflict
		}
		retained = rec.PVCUID
	}
	if in.Action != "read" && in.Action != "enable" && rec.Generation != in.Generation {
		return nil, ErrConflict
	}
	switch in.Action {
	case "read":
	case "enable":
		if !enable || !rec.IdentityActive || !rec.GroupPresent {
			return nil, ErrConflict
		}
		if rec.Phase == "revoked" {
			if !rec.ManualRevoked || rec.Generation != in.Generation || (retained == "" && rec.PVCUID != "") {
				return nil, ErrConflict
			}
			if err = s.exchangeHomeMatches(ctx, tx, owner, uid); err != nil {
				return nil, err
			}
			_, err = tx.Exec(ctx, `UPDATE exchange_bindings SET enabled=true,manual_revoked=false,
                phase='pending',generation=generation+1,revision=revision+1,pvc_uid='',volume_handle='',updated_at=now()
                WHERE storage_id=$1`, sid)
		}
	case "ready":
		if !enable || !rec.Enabled || !canonicalClaimUID(in.PVC) ||
			(retained != "" && retained != in.PVC) {
			return nil, ErrConflict
		}
		if err = s.exchangeHomeMatches(ctx, tx, owner, uid); err != nil {
			return nil, err
		}
		retained = in.PVC
		if rec.Phase == "pending" {
			_, err = tx.Exec(ctx, `UPDATE exchange_bindings SET phase='ready',revision=revision+1,
                pvc_uid=$2,volume_handle=$3,updated_at=now() WHERE storage_id=$1`, sid, retained, "pvc-"+retained)
		}
	case "revoke":
		// A setup interrupted after bootstrap but before 'ready' can still
		// be withdrawn. Keep its verified disk, even if it was never mounted.
		if in.PVC != "" {
			if !canonicalClaimUID(in.PVC) || (retained != "" && retained != in.PVC) ||
				(retained == "" && rec.Phase != "pending") {
				return nil, ErrConflict
			}
			retained = in.PVC
		}
		if enable || !active && p.Retirement != "retiring" || p.Retirement == "checking" || p.Busy {
			return nil, ErrConflict
		}
		if rec.Enabled || !rec.ManualRevoked || (p.Retirement == "retiring" && rec.IdentityActive) {
			_, err = tx.Exec(ctx, `UPDATE exchange_bindings SET manual_revoked=true,enabled=false,
                identity_active=identity_active AND $2,phase='revoked',generation=generation+1,revision=revision+1,updated_at=now()
                WHERE storage_id=$1`, sid, p.Retirement != "retiring")
		}
	default:
		return nil, ErrStudentOptions
	}
	if err != nil {
		return nil, err
	}
	if in.Action != "read" {
		if retained != "" {
			if err = retainExchangeVolume(ctx, tx, sid, retained, "pvc-"+retained); err != nil {
				return nil, err
			}
		}
		if err = bumpExchangeLedger(ctx, tx, owner); err != nil {
			return nil, err
		}
		rec, err = s.exchangeByStorage(ctx, tx, sid)
		if err != nil {
			return nil, err
		}
		if err = appendAuditTx(ctx, tx, model.AuditEvent{Action: "student.exchange." + in.Action, ActorID: actor,
			SubjectID: &owner, ResourceID: p.ID.String(), ResourceType: "student", Decision: "info",
			NewState: map[string]any{"generation": rec.Generation, "phase": rec.Phase}}); err != nil {
			return nil, err
		}
	}
	return &ServiceExchange{ExchangeBinding: rec.ExchangeBinding, Phase: rec.Phase, PVC: rec.PVCUID, Retained: retained}, tx.Commit(ctx)
}
