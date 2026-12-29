package homebackup

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"strings"
	"time"
)

// HTTPReporter uses an explicit storage bearer token. It never substitutes a
// runtime identity and never logs the response body.
type HTTPReporter struct {
	BaseURL string
	Token   string
	HTTP    *http.Client
}

func (r HTTPReporter) ReportScheduledObservation(ctx context.Context, obs Observation) error {
	return r.post(ctx, "/internal/v1/storage/home/backups/observations", obs, nil)
}

func (r HTTPReporter) ReportLocation(ctx context.Context, location Location) error {
	var ack struct {
		Accepted bool   `json:"accepted"`
		OwnerID  string `json:"owner_id"`
		Volume   string `json:"volume_name"`
		Kind     string `json:"backend_kind"`
	}
	if err := r.post(ctx, "/internal/v1/storage/home/observations", location, &ack); err != nil {
		return err
	}
	if !ack.Accepted || ack.OwnerID != location.OwnerID || ack.Volume != location.Volume || ack.Kind != "longhorn" {
		return errors.New("storage location acknowledgement mismatch")
	}
	return nil
}

func (r HTTPReporter) post(ctx context.Context, path string, observation, ack any) error {
	if r.Token == "" {
		return fmt.Errorf("storage identity is required")
	}
	body, err := json.Marshal(observation)
	if err != nil {
		return err
	}
	client := http.Client{Timeout: 15 * time.Second}
	if r.HTTP != nil {
		client = *r.HTTP
	}
	// A storage credential belongs only to this internal listener.
	client.CheckRedirect = func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, strings.TrimSuffix(r.BaseURL, "/")+path, bytes.NewReader(body))
	if err != nil {
		return err
	}
	req.Header.Set("Authorization", "Bearer "+r.Token)
	req.Header.Set("Content-Type", "application/json")
	resp, err := client.Do(req)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return fmt.Errorf("storage observation returned HTTP %d", resp.StatusCode)
	}
	const maxAck = 16 << 10
	payload, err := io.ReadAll(io.LimitReader(resp.Body, maxAck+1))
	if ack != nil && (err != nil || len(payload) > maxAck || json.Unmarshal(payload, ack) != nil) {
		return errors.New("invalid storage acknowledgement")
	}
	return nil
}
