package exchangesync

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strings"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/store"
)

// PolicyHTTP calls the existing internal Policy status/readback APIs. It holds
// only an exchange-sync service token, not a database credential.
type PolicyHTTP struct {
	BaseURL string
	Token   string
	Client  HTTPDoer
}

func (p *PolicyHTTP) client() HTTPDoer {
	if p.Client != nil {
		return p.Client
	}
	return &http.Client{Timeout: 10 * time.Second}
}

type policyState struct {
	StorageID      string `json:"storage_id"`
	CoderUUID      string `json:"coder_uuid"`
	Issuer         string `json:"issuer"`
	Subject        string `json:"subject"`
	NCUID          string `json:"nc_uid"`
	PosixUID       int    `json:"posix_uid"`
	Enabled        bool   `json:"enabled"`
	Generation     int64  `json:"generation"`
	Phase          string `json:"phase"`
	Claim          string `json:"claim"`
	Namespace      string `json:"namespace"`
	PVCUID         string `json:"pvc_uid"`
	VolumeHandle   string `json:"volume_handle"`
	IdentityActive bool   `json:"identity_active"`
	GroupPresent   bool   `json:"group_present"`
	ManualRevoked  bool   `json:"manual_revoked"`
}

func (p *PolicyHTTP) do(ctx context.Context, method, path string, body any) ([]byte, error) {
	var raw []byte
	if body != nil {
		var err error
		raw, err = json.Marshal(body)
		if err != nil {
			return nil, err
		}
	}
	req, err := http.NewRequestWithContext(ctx, method, strings.TrimRight(p.BaseURL, "/")+path, bytes.NewReader(raw))
	if err != nil {
		return nil, err
	}
	req.Header.Set("Content-Type", "application/json")
	if p.Token != "" {
		req.Header.Set("Authorization", "Bearer "+p.Token)
	}
	resp, err := p.client().Do(req)
	if err != nil {
		return nil, &PolicyError{Path: path, Retryable: true, Err: err}
	}
	defer resp.Body.Close()
	out, err := io.ReadAll(io.LimitReader(resp.Body, 4<<20))
	if err != nil {
		return nil, &PolicyError{Path: path, Retryable: true, Err: err}
	}
	if resp.StatusCode != http.StatusOK {
		return nil, &PolicyError{Path: path, Code: resp.StatusCode, Retryable: resp.StatusCode == 429 || resp.StatusCode >= 500, Err: fmt.Errorf("policy returned %d", resp.StatusCode)}
	}
	return out, nil
}

type PolicyError struct {
	Path      string
	Code      int
	Retryable bool
	Err       error
}

func (e *PolicyError) Error() string {
	if e.Err != nil {
		return fmt.Sprintf("policy %s: %v", e.Path, e.Err)
	}
	return fmt.Sprintf("policy %s returned HTTP %d", e.Path, e.Code)
}
func (e *PolicyError) Unwrap() error { return e.Err }

func (p *PolicyHTTP) GetBinding(ctx context.Context, storageID string) (*store.ExchangeRecord, error) {
	path := "/internal/v1/storage/exchange/bindings/" + url.PathEscape(storageID)
	raw, err := p.do(ctx, http.MethodGet, path, nil)
	if err != nil {
		return nil, err
	}
	var state policyState
	if err := json.Unmarshal(raw, &state); err != nil {
		return nil, &PolicyError{Path: path, Retryable: true, Err: err}
	}
	id, err := uuid.Parse(state.CoderUUID)
	if err != nil {
		return nil, &PolicyError{Path: path, Retryable: true, Err: err}
	}
	rec := &store.ExchangeRecord{ExchangeBinding: store.ExchangeBinding{StorageID: state.StorageID, CoderUUID: id, NCUID: state.NCUID, PosixUID: state.PosixUID, Enabled: state.Enabled, Generation: state.Generation},
		Issuer: state.Issuer, Subject: state.Subject, Claim: state.Claim, Namespace: state.Namespace, Phase: state.Phase, PVCUID: state.PVCUID, VolumeHandle: state.VolumeHandle,
		IdentityActive: state.IdentityActive, GroupPresent: state.GroupPresent, ManualRevoked: state.ManualRevoked}
	return rec, nil
}

func (p *PolicyHTTP) SyncStatus(ctx context.Context, storageID string, active, group bool, expected int64) error {
	body := map[string]any{"storage_id": storageID, "active": active, "group_present": group, "expected_generation": expected}
	_, err := p.do(ctx, http.MethodPost, "/internal/v1/storage/exchange/status", body)
	return err
}
