package policy

import (
	"fmt"
	"strings"

	"lab.example.org/lab-runtime/internal/exchangevolume/binding"
	"lab.example.org/lab-runtime/internal/id"
)

// Validate checks the envelope before anything is projected. A snapshot that
// does not match the frozen shape is a hard error, not a partial update.
func (s DesiredState) Validate() error {
	if s.APIVersion != APIVersion || s.Kind != KindWant {
		return fmt.Errorf("unexpected desired state envelope %s/%s", s.APIVersion, s.Kind)
	}
	if s.Version != 1 {
		return fmt.Errorf("unsupported desired state version %d", s.Version)
	}
	if s.Users == nil || s.GeneratedAt.IsZero() {
		return fmt.Errorf("desired state must include users and generated_at")
	}
	if s.Revision <= 0 {
		return fmt.Errorf("desired state revision must be positive, got %d", s.Revision)
	}
	if s.Provisioner.Namespace == "" || s.Provisioner.ServiceAccount == "" {
		return fmt.Errorf("desired state must name the provisioner identity")
	}
	if s.Coder.Namespace == "" || s.Coder.ServicePort <= 0 {
		return fmt.Errorf("desired state must name the coder service")
	}
	seen := map[string]bool{}
	seenExchangeStorage := map[string]bool{}
	seenExchangeClaims := map[string]bool{}
	for i, user := range s.Users {
		if err := user.Validate(); err != nil {
			return fmt.Errorf("users[%d]: %w", i, err)
		}
		if seen[user.UserID] {
			return fmt.Errorf("duplicate user %s", user.UserID)
		}
		if user.Exchange != nil {
			if seenExchangeStorage[user.Exchange.StorageID] {
				return fmt.Errorf("duplicate exchange storage_id %s", user.Exchange.StorageID)
			}
			if seenExchangeClaims[user.Exchange.Claim] {
				return fmt.Errorf("duplicate exchange claim %s", user.Exchange.Claim)
			}
			seenExchangeStorage[user.Exchange.StorageID] = true
			seenExchangeClaims[user.Exchange.Claim] = true
		}
		if view := user.ProjectViewID; view != "" {
			if seenExchangeStorage[view] {
				return fmt.Errorf("reused DAV binding %s", view)
			}
			seenExchangeStorage[view] = true
		}
		seen[user.UserID] = true
	}
	return nil
}

// Validate checks one projected user.
func (u User) Validate() error {
	if u.UserID == "" || u.Namespace == "" {
		return fmt.Errorf("user id and namespace are required")
	}
	if expected := NamespaceFor(u.UserID); u.Namespace != expected {
		return fmt.Errorf("namespace %q does not match the frozen derivation %q", u.Namespace, expected)
	}
	if u.CloudMode != "" && (!u.ManagedStudent || u.Exchange == nil ||
		(u.CloudMode != "none" && u.CloudMode != "exchange" && u.CloudMode != "projects")) {
		return fmt.Errorf("invalid student Cloud observation")
	}
	if view := u.ProjectViewID; view != "" {
		volume, bound := strings.CutPrefix(u.Home.Volume, "pvc-")
		if !u.ManagedStudent || u.Status != "active" || !u.Home.Ready || !bound || !id.Valid(volume) ||
			(u.Exchange != nil && (u.Exchange.Phase != "revoked" || u.Exchange.StorageID == view ||
				u.Exchange.VolumeHandle == u.Home.Volume)) || (u.CloudMode != "" && u.CloudMode != "none") ||
			!binding.ValidID(view) {
			return fmt.Errorf("project views require an independent, active Home binding")
		}
	}
	if u.ManagedTraining {
		h := u.Home
		if u.Status != "active" || !h.Ready || !h.Initialized || h.Namespace != u.Namespace ||
			h.Claim != HomeClaimFor(u.UserID) || h.BackendKind != "longhorn" ||
			h.StorageClass != "lab-home-longhorn" || h.CSIDriver != "driver.longhorn.io" ||
			h.UID == nil || h.GID == nil || *h.UID < 1000 || *h.GID != *h.UID ||
			!ValidTrainingVolume(u.UserID, h.Volume) {
			return fmt.Errorf("training entitlement requires an active, bound personal volume")
		}
	}
	if u.ManagedStudent {
		h := u.Home
		if !id.Valid(u.UserID) || h.Namespace != u.Namespace || h.Claim != HomeClaimFor(u.UserID) ||
			h.BackendKind != "longhorn" || h.StorageClass != "lab-home-longhorn" || h.CSIDriver != "driver.longhorn.io" ||
			h.UID == nil || h.GID == nil || *h.UID < 200000 || *h.UID > 999999 || *h.GID != *h.UID ||
			h.RequestedBytes == nil || *h.RequestedBytes <= 0 || u.Quota.HomeStorageBytes < *h.RequestedBytes ||
			(h.Ready && (!h.Initialized || h.Volume == "")) {
			return fmt.Errorf("managed student is missing the registered Home binding")
		}
	}
	if u.SSD != nil {
		if u.SSD.OwnerID != "" && u.SSD.OwnerID != u.UserID {
			return fmt.Errorf("ssd owner %q does not match the user", u.SSD.OwnerID)
		}
		if u.SSD.Namespace != "" && u.SSD.Namespace != u.Namespace {
			return fmt.Errorf("ssd namespace %q does not match the user namespace", u.SSD.Namespace)
		}
		switch u.SSD.Status {
		case "READY":
			if u.SSD.Claim == "" || u.SSD.UID == nil || u.SSD.GID == nil || *u.SSD.UID <= 0 || *u.SSD.GID <= 0 {
				return fmt.Errorf("ready ssd space must carry claim and registered uid/gid")
			}
		case "", "PENDING", "PROVISIONING", "FAILED", "UNAVAILABLE", "NOT_CONFIGURED":
		default:
			return fmt.Errorf("unknown ssd status %q", u.SSD.Status)
		}
	}
	q := u.Quota
	for name, value := range map[string]int64{
		"cpu_millicores": q.CPUMillicores, "memory_bytes": q.MemoryBytes,
		"ephemeral_storage_bytes": q.EphemeralStorageByte,
	} {
		if value < 0 {
			return fmt.Errorf("%s must not be negative", name)
		}
	}
	if q.GPUTotal < 0 || q.GPUStandard < 0 || q.GPUPremium < 0 || q.Pods < 0 {
		return fmt.Errorf("quota counters must not be negative")
	}
	if q.GPUTotal != q.GPUStandard+q.GPUPremium {
		return fmt.Errorf("gpu_total %d != gpu_standard+gpu_premium", q.GPUTotal)
	}
	if u.Home.Ready && u.Home.Claim == "" {
		return fmt.Errorf("a ready home must carry a claim")
	}
	if u.Home.Claim != "" && u.Home.Claim != HomeClaimFor(u.UserID) {
		return fmt.Errorf("home claim %q does not match the frozen rule", u.Home.Claim)
	}
	if u.Exchange != nil {
		if err := u.Exchange.Validate(u.Home.UID); err != nil {
			return err
		}
	}
	for _, ws := range u.Workspaces {
		if ws.ID == "" {
			return fmt.Errorf("workspace entries need an id")
		}
	}
	return nil
}

const ExchangeCapacityBytes = binding.CapacityBytes

// NamespaceFor is the frozen namespace derivation.
func NamespaceFor(userID string) string { return "coder-u-" + userID }

// HomeClaimFor is the frozen claim derivation: home-<uuid32>.
func HomeClaimFor(userID string) string {
	return "home-" + strings.ReplaceAll(userID, "-", "")
}

// A small number of pre-migration Homes have a retained PV with an owner-derived
// name. Training additionally checks a recorded claim, PV and driver identity.
func ValidTrainingVolume(owner, volume string) bool {
	return id.Valid(owner) && (strings.HasPrefix(volume, "pvc-") && id.Valid(strings.TrimPrefix(volume, "pvc-")) ||
		volume == "lab-"+HomeClaimFor(owner)+"-r34")
}
