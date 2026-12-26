package artifact

import (
	"regexp"
	"slices"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
)

var hex256 = regexp.MustCompile(`^[a-f0-9]{64}$`)

func ValidChunkHash(hash string) bool { return hex256.MatchString(hash) }

// Receipt is the private storage protocol. It intentionally has no approval,
// environment, visibility, runtime image reference or lease fields.
type Receipt struct {
	ID          uuid.UUID                  `json:"id"`
	Status      string                     `json:"status"`
	SizeBytes   int64                      `json:"size_bytes"`
	Offset      int64                      `json:"offset"`
	Jupyter     bool                       `json:"jupyter"`
	Digest      string                     `json:"digest"`
	Checks      []model.PersonalImageCheck `json:"checks"`
	ChunkHashes []string                   `json:"chunk_hashes"`
	Reason      string                     `json:"reason"`
}

func CanPoll(p *model.PersonalImage) bool {
	return p != nil && (p.Status == "uploading" || p.Status == "checking")
}

// Validate checks a receipt against the exact image we asked about. The store
// retries checks on the original bytes; it does not rewind the upload.
func (r Receipt) Validate(p *model.PersonalImage) error {
	if p == nil || p.ID == uuid.Nil || p.ID != r.ID || r.SizeBytes < 0 || r.Offset < p.Offset || r.Offset > r.SizeBytes {
		return ErrResponse
	}
	if r.Digest != "" && !model.ValidImageDigest(r.Digest) || p.Digest != "" && r.Digest != p.Digest {
		return ErrResponse
	}
	switch p.Source {
	case "upload":
		if r.SizeBytes != p.SizeBytes || r.SizeBytes == 0 {
			return ErrResponse
		}
		if r.Offset != r.SizeBytes && r.Status != "uploading" && r.Status != "revoked" {
			return ErrResponse
		}
	case "registry":
		if r.Status == "uploading" || r.Offset != 0 {
			return ErrResponse
		}
	default:
		return ErrResponse
	}
	switch r.Status {
	case "uploading":
		if p.Status != "uploading" || r.Digest != "" || (r.Offset != r.SizeBytes && r.Offset%ChunkBytes != 0) {
			return ErrResponse
		}
		if r.Offset > 0 && len(r.ChunkHashes) == 0 {
			return ErrResponse
		}
	case "verified":
		if !model.ValidImageDigest(r.Digest) || r.SizeBytes < 1 || !model.ImageChecksPassed(r.Checks) {
			return ErrResponse
		}
	case "checking", "failed", "revoked":
	default:
		return ErrResponse
	}
	// Only uploading replies normally contain the resume hashes.
	if len(r.ChunkHashes) > 0 {
		if r.Offset == 0 || int64(len(r.ChunkHashes)) != 1+(r.Offset-1)/ChunkBytes ||
			len(r.ChunkHashes) < len(p.ChunkHashes) || !slices.Equal(p.ChunkHashes, r.ChunkHashes[:len(p.ChunkHashes)]) {
			return ErrResponse
		}
		for _, hash := range r.ChunkHashes {
			if !ValidChunkHash(hash) {
				return ErrResponse
			}
		}
	}
	return nil
}
