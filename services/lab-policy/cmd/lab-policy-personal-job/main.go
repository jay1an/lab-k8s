// Command lab-policy-personal-job is the low-privilege R57 image job worker.
// It claims a leased W2 job, invokes the configured fixed W1 command, and
// writes only its validated result back. It never exposes the web process to
// node privileges and never invokes a shell.
package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/exec"
	"os/signal"
	"strings"
	"syscall"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

type jobInput struct {
	Action  string `json:"action"`
	ID      string `json:"id"`
	Digest  string `json:"digest"`
	Pool    string `json:"pool"`
	LeaseID string `json:"lease_id"`
}
type jobOutput struct {
	ID       string                     `json:"id"`
	Digest   string                     `json:"digest"`
	OK       bool                       `json:"ok"`
	Checks   []model.PersonalImageCheck `json:"checks"`
	Jupyter  bool                       `json:"jupyter"`
	ImageRef string                     `json:"image_ref"`
	Nodes    []string                   `json:"nodes"`
	Reason   string                     `json:"reason"`
	LeaseID  string                     `json:"lease_id"`
}

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, "lab-policy-personal-job:", err)
		os.Exit(1)
	}
}

func split(raw string) []string {
	out := []string{}
	for _, p := range strings.Split(raw, ",") {
		if v := strings.TrimSpace(p); v != "" {
			out = append(out, v)
		}
	}
	return out
}

func run() error {
	dsn := strings.TrimSpace(os.Getenv("LAB_POLICY_DATABASE_URL"))
	cmdPath := strings.TrimSpace(os.Getenv("LAB_POLICY_PERSONAL_IMAGE_W1_COMMAND"))
	if dsn == "" || cmdPath == "" {
		return errors.New("LAB_POLICY_DATABASE_URL and LAB_POLICY_PERSONAL_IMAGE_W1_COMMAND are required")
	}
	owner := strings.TrimSpace(os.Getenv("LAB_POLICY_PERSONAL_IMAGE_JOB_OWNER"))
	if owner == "" {
		owner = "personal-image-job"
	}
	targetNodes := split(os.Getenv("LAB_POLICY_PERSONAL_IMAGE_NODES"))
	once := strings.EqualFold(os.Getenv("LAB_POLICY_PERSONAL_IMAGE_JOB_ONCE"), "true")
	w3URL := strings.TrimSpace(os.Getenv("LAB_POLICY_PERSONAL_IMAGES_W3_URL"))
	w3Token := strings.TrimSpace(os.Getenv("LAB_POLICY_PERSONAL_IMAGES_W3_TOKEN"))
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	pg, err := store.Open(ctx, dsn)
	if err != nil {
		return err
	}
	defer pg.Close()
	for {
		if w3URL != "" {
			if err := syncArtifacts(ctx, pg, w3URL, w3Token); err != nil {
				fmt.Fprintln(os.Stderr, "sync:", err)
			}
		}
		if err := one(ctx, pg, cmdPath, owner, targetNodes); err != nil {
			fmt.Fprintln(os.Stderr, "job:", err)
		}
		if once {
			return nil
		}
		select {
		case <-ctx.Done():
			return nil
		case <-time.After(2 * time.Second):
		}
	}
}

func one(ctx context.Context, pg *store.PG, cmdPath, owner string, targetNodes []string) error {
	if len(targetNodes) == 0 {
		return errors.New("LAB_POLICY_PERSONAL_IMAGE_NODES is required")
	}
	lease, err := pg.ClaimPersonalImageJob(ctx, owner, 7*time.Minute, time.Now().UTC())
	if err != nil || lease == nil {
		return err
	}
	id, _ := uuid.Parse(fmt.Sprint(lease["id"]))
	action := fmt.Sprint(lease["action"])
	digest := fmt.Sprint(lease["digest"])
	pool := fmt.Sprint(lease["pool"])
	leaseID := uuid.MustParse(fmt.Sprint(lease["lease_id"]))
	img, err := pg.GetPersonalImage(ctx, id)
	if err != nil || img == nil {
		_ = pg.CompletePersonalImageJob(ctx, id, owner, leaseID, "failed", digest, nil, time.Now().UTC())
		return err
	}
	eligible := false
	switch action {
	case "probe":
		eligible = img.Status == "checking" && img.Digest == digest
	case "prepare":
		eligible = (img.Status == "pending" || img.Status == "preparing") && img.Digest == digest && img.ApprovedAt != nil && img.Visibility == "private"
	}
	if !eligible {
		return nim(pg.CompletePersonalImageJob(ctx, id, owner, leaseID, "revoked", digest, nil, time.Now().UTC()))
	}
	// The target node set is part of the lease evidence and is non-empty.
	if err := pg.SetPersonalImageJobNodesForLease(ctx, id, owner, leaseID, action, digest, targetNodes, time.Now().UTC()); err != nil {
		return err
	}
	in := jobInput{Action: action, ID: id.String(), Digest: digest, Pool: pool, LeaseID: leaseID.String()}
	raw, _ := json.Marshal(in)
	runCtx, cancel := context.WithTimeout(ctx, 5*time.Minute)
	defer cancel()
	cmd := exec.CommandContext(runCtx, cmdPath)
	cmd.Env = w1Environment()
	cmd.Stdin = bytes.NewReader(raw)
	var out, errb bytes.Buffer
	cmd.Stdout = &out
	cmd.Stderr = &errb
	cmdErr := cmd.Run()
	now := time.Now().UTC()
	// Commit atomically validates the lease, stage, approval, exact node set and
	// digest before changing both image and job. A revoked/expired lease never
	// revives a personal image.
	commit := func(ok bool, checks []model.PersonalImageCheck, imageRef string, resultJupyter bool, nodes []string, reason string) error {
		if reason == "" && action == "prepare" && ok {
			reason = ""
		}
		if reason == "" && !ok {
			reason = "image job failed; retry is allowed"
		}
		if reason == "" && action == "prepare" && ok && (len(nodes) == 0 || imageRef == "") {
			reason = "image preparation was incomplete"
		}
		committed, cErr := pg.CommitPersonalImageJob(ctx, id, owner, leaseID, action, digest, ok, checks, imageRef, resultJupyter, nodes, targetNodes, reason, now)
		if cErr != nil {
			return cErr
		}
		if !committed {
			// A rejected commit (node/config/lease/stage mismatch) must not mark
			// the item ready or destroy the lease evidence. It remains
			// recoverable by retry/reclaim after the lease expires.
			return errors.New("personal image job commit rejected; lease/stage/node evidence is not current")
		}
		return nil
	}
	if cmdErr != nil {
		reason := "image job failed; retry is allowed"
		if strings.TrimSpace(errb.String()) != "" {
			reason = strings.TrimSpace(errb.String())
			if len(reason) > 200 {
				reason = reason[:200]
			}
		}
		cur, _ := pg.GetPersonalImage(ctx, id)
		if cur != nil && (cur.Status == "revoked" || cur.Status == "rejected") {
			_ = pg.CompletePersonalImageJob(ctx, id, owner, leaseID, "revoked", digest, nil, now)
			return errors.New("personal image was revoked during job")
		}
		return commit(false, nil, "", false, nil, reason)
	}
	var result jobOutput
	if err := json.Unmarshal(out.Bytes(), &result); err != nil {
		return commit(false, nil, "", false, nil, "W1 job result JSON is invalid")
	}
	if result.ID != id.String() || result.Digest != digest || result.LeaseID != leaseID.String() {
		return commit(false, nil, "", false, nil, "W1 job result id/digest/lease mismatch")
	}
	if !result.OK {
		reason := strings.TrimSpace(result.Reason)
		if reason == "" {
			reason = "image check failed"
		}
		return commit(false, result.Checks, "", result.Jupyter, result.Nodes, reason)
	}
	return commit(true, result.Checks, result.ImageRef, result.Jupyter, result.Nodes, "")
}

// syncArtifacts polls W3 for non-terminal artifacts. Only uploading/checking
// rows are advanced; a probe conclusion or approval is never overwritten.
func syncArtifacts(ctx context.Context, pg *store.PG, base, token string) error {
	items, err := pg.ListPersonalImages(ctx, nil, true)
	if err != nil {
		return err
	}
	for i := range items {
		p := &items[i]
		if p.Status != "uploading" && p.Status != "checking" {
			continue
		}
		req, err := http.NewRequestWithContext(ctx, http.MethodGet, strings.TrimRight(base, "/")+"/v1/artifacts/"+p.ID.String(), nil)
		if err != nil {
			return err
		}
		if token != "" {
			req.Header.Set("Authorization", "Bearer "+token)
		}
		resp, err := (&http.Client{Timeout: 10 * time.Second}).Do(req)
		if err != nil {
			return err
		}
		raw, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
		resp.Body.Close()
		if resp.StatusCode != 200 {
			return errors.New("W3 artifact status query failed")
		}
		var remote map[string]any
		if err := json.Unmarshal(raw, &remote); err != nil {
			return err
		}
		status := fmt.Sprint(remote["status"])
		fields := map[string]any{"updated_at": time.Now().UTC()}
		for _, k := range []string{"digest", "reason"} {
			if v, ok := remote[k].(string); ok && v != "" {
				fields[k] = v
			}
		}
		for _, k := range []string{"checks", "chunk_hashes"} {
			if v, ok := remote[k]; ok {
				fields[k] = mustJSON(v)
			}
		}
		if v, ok := remote["offset"]; ok {
			fields["offset_bytes"] = v
		}
		if v, ok := remote["size_bytes"]; ok {
			fields["size_bytes"] = v
		}
		if v, ok := remote["jupyter"].(bool); ok {
			fields["jupyter"] = v
		}
		next := ""
		switch status {
		case "uploading":
			if p.Status == "uploading" {
				next = "uploading"
			}
		case "checking":
			next = "checking"
		case "verified":
			next = "checking"
		case "failed":
			next = "failed"
		case "revoked":
			next = "revoked"
		}
		if next == "" {
			continue
		}
		fields["status"] = next
		ok, err := pg.UpdatePersonalImageIf(ctx, p.ID, p.Status, fields)
		if err != nil {
			return err
		}
		if !ok {
			continue
		}
		if next == "checking" {
			fresh, _ := pg.GetPersonalImage(ctx, p.ID)
			if fresh != nil && fresh.Digest != "" {
				_ = pg.EnsureProbeJob(ctx, fresh.ID, fresh.Digest, fresh.Pool, time.Now().UTC())
			}
		}
	}
	return nil
}

func nim(err error) error   { return err }
func mustJSON(v any) []byte { b, _ := json.Marshal(v); return b }

// w1Environment exposes only the fixed W1 command's protocol inputs and
// read-only identities. Policy database credentials and W3 write tokens are
// never inherited by the untrusted-image client process.
func w1Environment() []string {
	out := []string{}
	for _, kv := range os.Environ() {
		name := kv
		if i := strings.IndexByte(kv, '='); i >= 0 {
			name = kv[:i]
		}
		if strings.HasPrefix(name, "LAB_R57_") || name == "PATH" || name == "TMPDIR" || name == "HOME" || name == "LANG" || strings.HasPrefix(name, "LC_") {
			out = append(out, kv)
		}
	}
	return out
}
