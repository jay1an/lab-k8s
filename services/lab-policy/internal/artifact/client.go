// Package artifact is the Policy-side client for the private image store.
// The store owns uploaded bytes and static checks. Only Policy owns review,
// probe results, visibility and the choice of where an image can run.
package artifact

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"strconv"
	"strings"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
)

const (
	ChunkBytes  = 8 << 20
	maxResponse = 1 << 20
)

type Client struct {
	URL   string
	Token string
}

type HTTPError struct{ Status int }

func (e *HTTPError) Error() string {
	return fmt.Sprintf("image store returned HTTP %d", e.Status)
}

var ErrResponse = errors.New("invalid image store receipt")

func (c Client) request(ctx context.Context, method string, id uuid.UUID, suffix string, data []byte, chunkHash string, out any) error {
	path := strings.TrimRight(c.URL, "/") + "/v1/artifacts/" + id.String() + suffix
	req, err := http.NewRequestWithContext(ctx, method, path, bytes.NewReader(data))
	if err != nil {
		return errors.New("invalid image store address")
	}
	if c.Token != "" {
		req.Header.Set("Authorization", "Bearer "+c.Token)
	}
	timeout := 30 * time.Second
	if chunkHash != "" {
		timeout = time.Minute
		req.Header.Set("Content-Type", "application/octet-stream")
		req.Header.Set("X-Chunk-SHA256", chunkHash)
	} else if method != http.MethodGet {
		req.Header.Set("Content-Type", "application/json")
	}
	client := http.Client{Timeout: timeout, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	resp, err := client.Do(req)
	if err != nil {
		return errors.New("image store request failed")
	}
	defer resp.Body.Close()
	created := method == http.MethodPut && suffix == "" && resp.StatusCode == http.StatusCreated
	if resp.StatusCode != http.StatusOK && !created {
		return &HTTPError{resp.StatusCode}
	}
	raw, err := io.ReadAll(io.LimitReader(resp.Body, maxResponse+1))
	if err != nil || len(raw) > maxResponse || json.Unmarshal(raw, out) != nil {
		return ErrResponse
	}
	return nil
}

func (c Client) state(ctx context.Context, method string, id uuid.UUID, suffix string, data []byte) (Receipt, error) {
	// Zero is a valid initial size for registry downloads and a valid offset.
	// Explicit sentinels distinguish zero from a missing or null field.
	receipt := Receipt{SizeBytes: -1, Offset: -1}
	if err := c.request(ctx, method, id, suffix, data, "", &receipt); err != nil {
		return Receipt{}, err
	}
	if id == uuid.Nil || receipt.ID != id || receipt.Status == "" || receipt.SizeBytes < 0 || receipt.Offset < 0 {
		return Receipt{}, ErrResponse
	}
	return receipt, nil
}

func (c Client) Create(ctx context.Context, p *model.PersonalImage) (Receipt, error) {
	input := map[string]any{"owner_id": p.OwnerID, "pool": p.Pool, "source": p.Source, "size_bytes": p.SizeBytes}
	if p.Source == "registry" {
		input["reference"] = p.Reference
	}
	body, err := json.Marshal(input)
	if err != nil {
		return Receipt{}, err
	}
	return c.state(ctx, http.MethodPut, p.ID, "", body)
}

func (c Client) Get(ctx context.Context, id uuid.UUID) (Receipt, error) {
	return c.state(ctx, http.MethodGet, id, "", nil)
}

func (c Client) Complete(ctx context.Context, id uuid.UUID) (Receipt, error) {
	return c.state(ctx, http.MethodPost, id, "/complete", []byte("{}"))
}

func (c Client) Retry(ctx context.Context, id uuid.UUID) (Receipt, error) {
	return c.state(ctx, http.MethodPost, id, "/retry", []byte("{}"))
}

func (c Client) Revoke(ctx context.Context, id uuid.UUID) error {
	r, err := c.state(ctx, http.MethodPost, id, "/revoke", []byte("{}"))
	if err != nil {
		return err
	}
	if r.Status != "revoked" {
		return ErrResponse
	}
	return nil
}

// A replay may return a later offset than this chunk's end. Its missing
// hashes must then be read from the store rather than inferred from the PUT.
func (c Client) Chunk(ctx context.Context, p *model.PersonalImage, offset int64, hash string, data []byte) (int64, error) {
	length := int64(len(data))
	if offset < 0 || length < 1 || length > ChunkBytes || offset > p.SizeBytes-length || !ValidChunkHash(hash) {
		return 0, ErrResponse
	}
	var out struct {
		Offset *int64 `json:"offset"`
	}
	path := "/chunks?offset=" + strconv.FormatInt(offset, 10)
	if err := c.request(ctx, http.MethodPut, p.ID, path, data, hash, &out); err != nil {
		return 0, err
	}
	if out.Offset == nil || *out.Offset < offset+length || *out.Offset > p.SizeBytes {
		return 0, ErrResponse
	}
	return *out.Offset, nil
}
