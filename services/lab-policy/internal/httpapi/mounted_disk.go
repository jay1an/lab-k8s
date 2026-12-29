package httpapi

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"io"
	"os"
	"strings"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

// The operator collector publishes one bounded file. Policy needs no cluster
// client. Never use it to grant access, change capacity, or charge a quota.
func (s *Server) diskFile() string {
	if s.diskSamplesPath != "" {
		return s.diskSamplesPath
	}
	return "/etc/lab-mounted-disks/samples.json"
}

func homeReading(file string, h *model.Home, owner uuid.UUID, now time.Time) *PublicDiskUsage {
	if h == nil || owner == uuid.Nil || h.CoderUserID != owner || h.Status != model.HomeReady ||
		h.BackendKind != "longhorn" || h.Namespace != model.NamespaceFor(owner) || h.Claim != model.HomeClaim(owner) ||
		h.StorageClass != "lab-home-longhorn" || h.CSIDriver != "driver.longhorn.io" {
		return nil
	}
	return readDisk(file, "home", h.Namespace, h.Claim, h.InitializedClaimUID, h.VolumeName, now)
}

func exchangeReading(file string, rec *store.ExchangeRecord, owner uuid.UUID, now time.Time) *PublicDiskUsage {
	if owner == uuid.Nil || !rec.ReadyForUse() || owner != rec.CoderUUID {
		return nil
	}
	return readDisk(file, "exchange", rec.Namespace, rec.Claim, rec.PVCUID, rec.VolumeHandle, now)
}

// Match the immutable provisioning receipt and current owner. The binding
// fingerprint is shared with scripts/operations/r75/mounted.py.
func diskKey(kind, ns, claim, uid, volume string) string {
	sum := sha256.Sum256([]byte(strings.Join([]string{"v1", kind, ns, claim, uid, volume}, "|")))
	return hex.EncodeToString(sum[:])
}

type mountedDisk struct {
	At        int64  `json:"at"`
	Total     *int64 `json:"total"`
	Used      *int64 `json:"used"`
	Available *int64 `json:"available"`
	Files     *int64 `json:"files"`
	FreeFiles *int64 `json:"free_files"`
}

func readDisk(file, kind, ns, claim, uid, volume string, now time.Time) *PublicDiskUsage {
	id, err := uuid.Parse(uid)
	if err != nil || id == uuid.Nil || id.String() != uid || volume == "" {
		return nil
	}
	f, err := os.Open(file)
	if err != nil {
		return nil
	}
	defer f.Close()
	const limit = 512 << 10
	body, err := io.ReadAll(io.LimitReader(f, limit+1))
	var projection struct {
		Version int                        `json:"version"`
		At      int64                      `json:"at"`
		Volumes map[string]json.RawMessage `json:"volumes"`
	}
	if err != nil || len(body) > limit || json.Unmarshal(body, &projection) != nil ||
		projection.Version != 1 || projection.At > now.Unix() {
		return nil
	}
	var d mountedDisk
	raw := projection.Volumes[diskKey(kind, ns, claim, uid, volume)]
	if json.Unmarshal(raw, &d) != nil || d.At <= 0 || d.At > projection.At ||
		d.Total == nil || d.Used == nil || d.Available == nil || d.Files == nil || d.FreeFiles == nil ||
		*d.Total <= 0 || *d.Total > maxSafeInteger || *d.Used < 0 || *d.Available < 0 || *d.Used > *d.Total-*d.Available ||
		*d.Files <= 0 || *d.Files > maxSafeInteger || *d.FreeFiles < 0 || *d.FreeFiles > *d.Files {
		return nil
	}
	at := time.Unix(d.At, 0).UTC()
	age := now.Sub(at)
	if age > 7*24*time.Hour {
		return nil
	}
	status := "fresh"
	if age > 3*time.Minute {
		status = "stale"
	}
	stamp := at.Format(time.RFC3339)
	return &PublicDiskUsage{Status: status, Source: "kubelet", ObservedAt: &stamp, TotalBytes: d.Total,
		UsedBytes: d.Used, AvailableBytes: d.Available, Files: d.Files, FreeFiles: d.FreeFiles}
}
