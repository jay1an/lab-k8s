package model

import (
	"regexp"
	"strings"
	"time"

	"github.com/google/uuid"
)

// PersonalImageCheck is one immutable static/probe check result.
type PersonalImageCheck struct {
	Name    string `json:"name"`
	OK      bool   `json:"ok"`
	Message string `json:"message"`
}

// PersonalImage holds Policy's review and rollout state, not the stored bytes.
// RowVersion is a local compare-and-set token for a single round trip. It
// is never a public revision, an ordering key or durable identity.
type PersonalImage struct {
	RowVersion     string               `json:"-"`
	ID             uuid.UUID            `json:"id"`
	OwnerID        uuid.UUID            `json:"owner_id,omitempty"`
	OwnerLabel     string               `json:"owner_label,omitempty"`
	Name           string               `json:"name"`
	Pool           PoolID               `json:"pool"`
	Source         string               `json:"source"`
	Reference      string               `json:"-"`
	Status         string               `json:"status"`
	Visibility     string               `json:"visibility"`
	Offset         int64                `json:"offset"`
	SizeBytes      int64                `json:"size_bytes"`
	CreatedAt      time.Time            `json:"created_at"`
	Digest         string               `json:"digest,omitempty"`
	Reason         string               `json:"reason,omitempty"`
	Jupyter        bool                 `json:"jupyter,omitempty"`
	Environment    string               `json:"environment,omitempty"`
	AllowPublic    bool                 `json:"allow_public"`
	ImageRef       string               `json:"-"`
	Checks         []PersonalImageCheck `json:"checks,omitempty"`
	ChunkHashes    []string             `json:"chunk_hashes,omitempty"`
	ApprovedDigest string               `json:"-"`
	ApprovedBy     *uuid.UUID           `json:"-"`
	ApprovedAt     *time.Time           `json:"-"`
	PublishedAt    *time.Time           `json:"-"`
	RevokedAt      *time.Time           `json:"-"`
	UpdatedAt      time.Time            `json:"-"`
}

var imageDigestPattern = regexp.MustCompile(`^sha256:[0-9a-f]{64}$`)

func ValidImageDigest(digest string) bool { return imageDigestPattern.MatchString(digest) }
func PersonalEnvironment(id uuid.UUID) string {
	return "pi-" + strings.ReplaceAll(id.String(), "-", "")
}

func ImageChecksPassed(checks []PersonalImageCheck) bool {
	if len(checks) == 0 {
		return false
	}
	for _, check := range checks {
		if !check.OK || strings.TrimSpace(check.Name) == "" {
			return false
		}
	}
	return true
}

// WorkspaceReady is shared by the catalog, admission and publication.
// Visibility alone never makes an image executable. The approval, probe and
// prepared reference must still match the same immutable artifact.
func (p *PersonalImage) WorkspaceReady() bool {
	if p == nil || p.ID == uuid.Nil || p.Status != "ready" || p.RevokedAt != nil || p.ApprovedAt == nil ||
		p.ApprovedBy == nil || *p.ApprovedBy == uuid.Nil || !ValidImageDigest(p.Digest) ||
		p.ApprovedDigest != p.Digest || !ImageChecksPassed(p.Checks) ||
		p.ImageRef != "lab.local/personal@"+p.Digest || p.Environment != PersonalEnvironment(p.ID) {
		return false
	}
	return p.Visibility == "private" || (p.Visibility == "public" && p.AllowPublic && p.PublishedAt != nil)
}
