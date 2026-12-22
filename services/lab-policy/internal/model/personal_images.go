package model

import (
	"time"

	"github.com/google/uuid"
)

// PersonalImageCheck is one immutable static/probe check result.
type PersonalImageCheck struct {
	Name    string `json:"name"`
	OK      bool   `json:"ok"`
	Message string `json:"message"`
}

// PersonalImage is the W2-owned metadata/state row. Artifact bytes and the
// authoritative content digest/checks remain in W3.
type PersonalImage struct {
	ID          uuid.UUID            `json:"id"`
	OwnerID     uuid.UUID            `json:"owner_id,omitempty"`
	OwnerLabel  string               `json:"owner_label,omitempty"`
	Name        string               `json:"name"`
	Pool        PoolID               `json:"pool"`
	Source      string               `json:"source"`
	Reference   string               `json:"-"`
	Status      string               `json:"status"`
	Visibility  string               `json:"visibility"`
	Offset      int64                `json:"offset"`
	SizeBytes   int64                `json:"size_bytes"`
	CreatedAt   time.Time            `json:"created_at"`
	Digest      string               `json:"digest,omitempty"`
	Reason      string               `json:"reason,omitempty"`
	Jupyter     bool                 `json:"jupyter,omitempty"`
	Environment string               `json:"environment,omitempty"`
	AllowPublic bool                 `json:"allow_public"`
	ImageRef    string               `json:"-"`
	Checks      []PersonalImageCheck `json:"checks,omitempty"`
	ChunkHashes []string             `json:"chunk_hashes,omitempty"`
	ApprovedBy  *uuid.UUID           `json:"-"`
	ApprovedAt  *time.Time           `json:"-"`
	PublishedAt *time.Time           `json:"-"`
	RevokedAt   *time.Time           `json:"-"`
	UpdatedAt   time.Time            `json:"-"`
}
