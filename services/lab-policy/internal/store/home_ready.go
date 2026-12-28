package store

import (
	"context"
	"strings"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// The approved Home selects the proof to check. A worker cannot change
// its storage backend by mixing fields from two valid reports.
func validateStorageReady(ctx context.Context, tx pgx.Tx, userID uuid.UUID, quota int64, r model.StorageTaskReport, home *model.Home) error {
	if r.Claim != model.HomeClaim(userID) {
		return model.NewError(model.CodeAccessDenied, "the claim does not belong to this account").
			WithDetail("reason", "claim_mismatch")
	}
	if r.UID == nil || r.GID == nil {
		return model.NewError(model.CodeValidationFailed, "a READY report requires uid and gid").
			WithDetail("reason", "missing_identity")
	}
	if !validStorageID(*r.UID) || !validStorageID(*r.GID) {
		return model.NewError(model.CodeValidationFailed, "the POSIX identity is not a platform identity").
			WithDetail("reason", "unsupported_identity")
	}
	if r.HardLimitBytes == nil || *r.HardLimitBytes != quota || *r.HardLimitBytes%1048576 != 0 {
		return model.NewError(model.CodeConflict, "the reported capacity does not match the approved quota").
			WithDetail("reason", "quota_mismatch")
	}
	if r.NamespaceReady == nil || !*r.NamespaceReady {
		return model.NewError(model.CodeConflict, "the namespace is not ready").
			WithDetail("reason", "namespace_not_ready")
	}
	if r.HomeReady == nil || !*r.HomeReady {
		return model.NewError(model.CodeValidationFailed, "home_ready evidence is required").
			WithDetail("reason", "missing_home_ready")
	}
	// A resize or retry may confirm the existing binding but cannot replace it.
	if home.Namespace != "" && home.Namespace != r.Namespace {
		return model.NewError(model.CodeConflict, "the home already has another namespace")
	}
	if home.VolumeName != "" && home.VolumeName != r.Volume {
		return model.NewError(model.CodeConflict, "the home already has another volume").
			WithDetail("reason", "volume_rebinding")
	}
	if home.UID != nil && *home.UID != *r.UID {
		return model.NewError(model.CodeConflict, "the home already has another UID").
			WithDetail("reason", "identity_rebinding")
	}
	if home.GID != nil && *home.GID != *r.GID {
		return model.NewError(model.CodeConflict, "the home already has another GID").WithDetail("reason", "identity_rebinding")
	}
	switch home.BackendKind {
	case "longhorn":
		if r.BackendKind == "longhorn" && r.ProjectID == nil && r.ExportVerified == nil && r.ExportState == "" {
			return validateLonghornReady(ctx, tx, userID, quota, r)
		}
	case "", "nfs":
		if (r.BackendKind == "" || r.BackendKind == "nfs") && r.Longhorn == nil {
			if err := validateNFSReady(userID, r, home); err != nil {
				return err
			}
			return checkHomeVolume(ctx, tx, userID, "", r.Volume)
		}
	}
	return model.NewError(model.CodeConflict, "the storage report differs from the assigned backend").WithDetail("reason", "backend_mismatch")
}

// enforceValues are the only quota mechanisms accepted as Ready evidence.
var enforceValues = map[string]bool{
	"project-quota": true, "filesystem-quota": true,
	"project_quota": true, "filesystem_quota": true,
}

var exportStates = map[string]bool{"READY": true, "STATIC": true}

func validateNFSReady(userID uuid.UUID, r model.StorageTaskReport, home *model.Home) error {
	if r.Volume != "lab-home-"+strings.ReplaceAll(userID.String(), "-", "") {
		return model.NewError(model.CodeAccessDenied, "the volume does not belong to this account").
			WithDetail("reason", "volume_mismatch")
	}
	if r.ProjectID == nil || !validProjectID(*r.ProjectID) {
		return model.NewError(model.CodeValidationFailed, "a valid NFS project_id is required").
			WithDetail("reason", "unsupported_identity")
	}
	if home.ProjectID != nil && *home.ProjectID != *r.ProjectID {
		return model.NewError(model.CodeConflict, "the home already has another project ID").
			WithDetail("reason", "project_rebinding")
	}
	if !enforceValues[r.Enforce] {
		return model.NewError(model.CodeValidationFailed, "the enforcement mechanism is not supported").
			WithDetail("reason", "unsupported_enforcement")
	}
	if r.ExportVerified == nil || !*r.ExportVerified || !exportStates[r.ExportState] {
		return model.NewError(model.CodeConflict, "the export is not verified").
			WithDetail("reason", "export_unverified")
	}
	return nil
}

func validateLonghornReady(ctx context.Context, tx pgx.Tx, userID uuid.UUID, quota int64, r model.StorageTaskReport) error {
	if r.Enforce != "longhorn" {
		return model.NewError(model.CodeValidationFailed, "the Longhorn enforcement marker is not supported")
	}
	if r.Longhorn == nil || !r.Longhorn.Bound || r.Longhorn.AccessMode != "RWX" ||
		r.Longhorn.CapacityBytes != quota || !canonicalClaimUID(r.Longhorn.PVCUID) || r.Longhorn.PVName == "" ||
		r.Longhorn.StorageClass != "lab-home-longhorn" || r.Longhorn.CSIDriver != "driver.longhorn.io" {
		return model.NewError(model.CodeConflict, "Longhorn binding evidence is incomplete or mismatched")
	}
	if r.Volume != r.Longhorn.PVName {
		return model.NewError(model.CodeConflict, "the Longhorn volume does not match the bound PV")
	}
	// All Longhorn homes require the same initialization receipt, including
	// imported users and migrations that predate student_enrollments.
	var initialized bool
	err := tx.QueryRow(ctx, `SELECT EXISTS (
		SELECT FROM homes h JOIN home_identities i ON i.owner_id=h.coder_user_id
		WHERE h.coder_user_id=$1 AND h.initialized AND h.init_pvc_uid=$2
		  AND i.uid=$3 AND i.gid=$4 AND h.init_uid=i.uid AND h.init_gid=i.gid
	)`, userID, r.Longhorn.PVCUID, *r.UID, *r.GID).Scan(&initialized)
	if err != nil {
		return err
	}
	if !initialized {
		return model.NewError(model.CodeConflict, "registered home initialization evidence is required")
	}
	return checkHomeVolume(ctx, tx, userID, r.Longhorn.PVCUID, r.Volume)
}
