// Command lab-policy-personal-job verifies private images outside the web process.
package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"os/signal"
	"strings"
	"syscall"
	"time"

	"lab.internal/lab-policy/internal/artifact"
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
	ID      string `json:"id"`
	Digest  string `json:"digest"`
	LeaseID string `json:"lease_id"`
	store.ImageJobResult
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
	storeURL := strings.TrimSpace(os.Getenv("LAB_POLICY_PERSONAL_IMAGES_W3_URL"))
	storeToken := strings.TrimSpace(os.Getenv("LAB_POLICY_PERSONAL_IMAGES_W3_TOKEN"))
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	pg, err := store.Open(ctx, dsn)
	if err != nil {
		return err
	}
	defer pg.Close()
	for {
		var syncErr error
		if storeURL != "" {
			syncErr = syncArtifacts(ctx, pg, storeURL, storeToken)
		}
		jobErr := one(ctx, pg, cmdPath, owner, targetNodes)
		cycleErr := errors.Join(syncErr, jobErr)
		if once {
			return cycleErr
		}
		if cycleErr != nil {
			fmt.Fprintln(os.Stderr, "image worker:", cycleErr)
		}
		select {
		case <-ctx.Done():
			return nil
		case <-time.After(2 * time.Second):
		}
	}
}

func one(ctx context.Context, pg *store.PG, cmdPath, owner string, targetNodes []string) error {
	lease, err := pg.ClaimPersonalImageJob(ctx, owner, targetNodes, 7*time.Minute, time.Now().UTC())
	if err != nil || lease == nil {
		return err
	}
	result := execute(ctx, cmdPath, lease)
	committed, err := pg.CommitPersonalImageJob(ctx, *lease, result, time.Now().UTC())
	if err != nil {
		return err
	}
	if !committed {
		return errors.New("personal image job no longer matches its lease, approval or nodes")
	}
	return nil
}

// Never expose process stderr or arbitrary command output to a student.
// The executor may report an explicit reason through its typed reply.
func execute(ctx context.Context, cmdPath string, lease *store.ImageLease) store.ImageJobResult {
	in := jobInput{Action: lease.Action, ID: lease.ID.String(), Digest: lease.Digest, Pool: string(lease.Pool), LeaseID: lease.LeaseID.String()}
	raw, err := json.Marshal(in)
	if err != nil {
		return store.ImageJobResult{Reason: "invalid image job input"}
	}
	runCtx, cancel := context.WithTimeout(ctx, 5*time.Minute)
	defer cancel()
	cmd := exec.CommandContext(runCtx, cmdPath)
	cmd.Env = executorEnvironment()
	cmd.Stdin = bytes.NewReader(raw)
	var out jobOutput
	raw, err = cmd.Output()
	if err != nil {
		return store.ImageJobResult{Reason: "image job failed; retry is allowed"}
	}
	if json.Unmarshal(raw, &out) != nil {
		return store.ImageJobResult{Reason: "image executor returned invalid JSON"}
	}
	if out.ID != in.ID || out.LeaseID != in.LeaseID || out.Digest != in.Digest {
		return store.ImageJobResult{Reason: "image job result does not match its request"}
	}
	if out.OK {
		out.Reason = ""
	} else if strings.TrimSpace(out.Reason) == "" {
		out.Reason = "image check failed"
	}
	return out.ImageJobResult
}

// Process every eligible image even if an earlier receipt was unavailable.
// The store rechecks the version and the status after each network call.
func syncArtifacts(ctx context.Context, pg *store.PG, base, token string) error {
	images, err := pg.ListPendingArtifacts(ctx)
	if err != nil {
		return err
	}
	client := artifact.Client{URL: base, Token: token}
	var failures []error
	for i := range images {
		if err := ctx.Err(); err != nil {
			return err
		}
		p := &images[i]
		request, cancel := context.WithTimeout(ctx, 10*time.Second)
		receipt, err := client.Get(request, p.ID)
		cancel()
		if err == nil {
			_, err = pg.RecordArtifact(ctx, p, receipt, time.Now().UTC())
		}
		if err != nil {
			failures = append(failures, fmt.Errorf("image %s: %w", p.ID, err))
		}
	}
	return errors.Join(failures...)
}

// The executor receives read-only identities, never Policy's database
// credentials or the image store's write token.
func executorEnvironment() []string {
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
