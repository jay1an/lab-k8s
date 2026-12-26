// Package binding owns the experiment disk wire schema shared by Policy and Runtime.
package binding

import "fmt"

// Exchange is one owned experiment disk and its lifecycle evidence.
type Exchange struct {
	StorageID     string `json:"storage_id"`
	Claim         string `json:"claim"`
	PosixUID      int64  `json:"posix_uid"`
	CapacityBytes int64  `json:"capacity_bytes"`
	Generation    int64  `json:"generation"`
	Phase         string `json:"phase"`
	PVCUID        string `json:"pvc_uid"`
	VolumeHandle  string `json:"volume_handle"`
	// FullAccountDisabled is an explicit identity fact; absent/legacy remains
	// false and must never be inferred from phase or group membership.
	FullAccountDisabled bool `json:"full_account_disabled,omitempty"`
}

const CapacityBytes int64 = 10 << 30

// ValidID accepts the shared lower-case identifier format of exchange and DAV views.
func ValidID(storageID string) bool {
	if len(storageID) != 32 {
		return false
	}
	for _, c := range storageID {
		if !((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f')) {
			return false
		}
	}
	return true
}

// ValidateName checks the frozen storage/claim derivation.
func ValidateName(storageID, claim string) error {
	if !ValidID(storageID) {
		return fmt.Errorf("exchange storage_id must be 32 lowercase hex characters")
	}
	if claim != "exchange-"+storageID {
		return fmt.Errorf("exchange claim must be exchange-%s", storageID)
	}
	return nil
}

// Validate checks the wire contract. A nil Home UID is absent, not UID zero.
func (ex Exchange) Validate(homeUID *int64) error {
	if err := ValidateName(ex.StorageID, ex.Claim); err != nil {
		return err
	}
	if ex.PosixUID < 1000 || ex.PosixUID > 2147483646 {
		return fmt.Errorf("exchange posix_uid is out of range")
	}
	if homeUID != nil && *homeUID != ex.PosixUID {
		return fmt.Errorf("exchange posix_uid does not match the Home uid")
	}
	if ex.CapacityBytes != CapacityBytes {
		return fmt.Errorf("exchange capacity_bytes must be %d", CapacityBytes)
	}
	if ex.Generation < 1 {
		return fmt.Errorf("exchange generation must be positive")
	}
	switch ex.Phase {
	case "pending":
		if ex.PVCUID != "" || ex.VolumeHandle != "" {
			return fmt.Errorf("pending exchange must not carry pvc_uid or volume_handle")
		}
	case "ready":
		if ex.PVCUID == "" || ex.VolumeHandle == "" {
			return fmt.Errorf("ready exchange must carry pvc_uid and volume_handle")
		}
	case "revoked":
		if (ex.PVCUID == "") != (ex.VolumeHandle == "") {
			return fmt.Errorf("revoked exchange has partial volume evidence")
		}
	default:
		return fmt.Errorf("unknown exchange phase %q", ex.Phase)
	}
	return nil
}

// CreatedForRevocation reports whether the retained claim existed before
// this revocation. Its creation number is never rewritten on graduation.
func CreatedForRevocation(created, revoked int64) bool {
	return created > 0 && created < revoked
}
