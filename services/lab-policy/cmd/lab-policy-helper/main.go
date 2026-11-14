// Command lab-policy-helper runs inside a controlled Coder template.
//
// Coder injects CODER_WORKSPACE_ID and CODER_WORKSPACE_BUILD_ID into the
// Terraform process (provisioner/terraform/provision.go:373,379). The helper
// forwards those, plus the template and owner ids, to the internal Lab API and
// exits non-zero when admission fails, which fails the Terraform apply and the
// build. It never trusts user-supplied identity.
package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"time"
)

type request struct {
	APIVersion        string `json:"api_version"`
	Kind              string `json:"kind"`
	CoderUserID       string `json:"coder_user_id"`
	WorkspaceID       string `json:"workspace_id"`
	WorkspaceName     string `json:"workspace_name,omitempty"`
	TemplateID        string `json:"template_id"`
	TemplateVersionID string `json:"template_version_id,omitempty"`
	BuildID           string `json:"build_id"`
	BuildIntent       string `json:"build_intent,omitempty"`
	Transition        string `json:"transition"`
}

type response struct {
	Allow        bool   `json:"allow"`
	SpecRevision int64  `json:"spec_revision"`
	BuildID      string `json:"build_id"`
	Namespace    string `json:"namespace"`
	HomeClaim    string `json:"home_claim"`
	HomeVolume   string `json:"home_volume"`
	UID          int    `json:"uid"`
	GID          int    `json:"gid"`
	Reservation  struct {
		ID string `json:"id"`
	} `json:"reservation"`
	Code    string `json:"code"`
	Message string `json:"message"`
	Reason  string `json:"reason"`
}

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, "lab-policy-helper:", err)
		os.Exit(1)
	}
}

func run() error {
	base := os.Getenv("LAB_POLICY_INTERNAL_URL")
	token := os.Getenv("LAB_POLICY_PROVISIONER_TOKEN")
	if base == "" || token == "" {
		return fmt.Errorf("LAB_POLICY_INTERNAL_URL and LAB_POLICY_PROVISIONER_TOKEN are required")
	}
	workspaceID := os.Getenv("CODER_WORKSPACE_ID")
	buildID := os.Getenv("CODER_WORKSPACE_BUILD_ID")
	if workspaceID == "" || buildID == "" {
		return fmt.Errorf("CODER_WORKSPACE_ID and CODER_WORKSPACE_BUILD_ID are required; run this from a Coder template")
	}

	// Terraform passes the module inputs as JSON on stdin.
	var in struct {
		OwnerID    string `json:"owner_id"`
		TemplateID string `json:"template_id"`
		Workspace  string `json:"workspace_name"`
		Transition string `json:"transition"`
	}
	dec := json.NewDecoder(io.LimitReader(os.Stdin, 1<<20))
	if err := dec.Decode(&in); err != nil {
		return fmt.Errorf("read inputs: %w", err)
	}
	if in.OwnerID == "" || in.TemplateID == "" {
		return fmt.Errorf("owner_id and template_id are required")
	}
	if in.Transition == "" {
		in.Transition = "start"
	}

	body, err := json.Marshal(request{
		APIVersion: "lab.internal/v1", Kind: "WorkspaceAdmitRequest",
		CoderUserID: in.OwnerID, WorkspaceID: workspaceID, WorkspaceName: in.Workspace,
		TemplateID: in.TemplateID, BuildID: buildID,
		Transition: in.Transition,
	})
	if err != nil {
		return err
	}
	req, err := http.NewRequest(http.MethodPost, base+"/internal/v1/workspaces/admit", bytes.NewReader(body))
	if err != nil {
		return err
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Authorization", "Bearer "+token)
	client := &http.Client{Timeout: 4 * time.Second}
	resp, err := client.Do(req)
	if err != nil {
		return fmt.Errorf("lab policy is unavailable: %w", err)
	}
	defer resp.Body.Close()
	out, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	if resp.StatusCode != http.StatusOK {
		var e response
		_ = json.Unmarshal(out, &e)
		if e.Code != "" {
			return fmt.Errorf("%s: %s", e.Code, e.Message)
		}
		return fmt.Errorf("lab policy returned %d: %s", resp.StatusCode, bytes.TrimSpace(out))
	}
	var r response
	if err := json.Unmarshal(out, &r); err != nil {
		return fmt.Errorf("decode response: %w", err)
	}
	// external data sources require a JSON object whose values are all strings.
	if !r.Allow {
		return fmt.Errorf("admission refused this build (reservation %s)", r.Reservation.ID)
	}
	_ = json.NewEncoder(os.Stdout).Encode(map[string]string{
		"allow":          "true",
		"reservation_id": r.Reservation.ID,
		"spec_revision":  fmt.Sprintf("%d", r.SpecRevision),
		"build_id":       r.BuildID,
		"namespace":      r.Namespace,
		"home_claim":     r.HomeClaim,
		"home_volume":    r.HomeVolume,
		"uid":            fmt.Sprintf("%d", r.UID),
		"gid":            fmt.Sprintf("%d", r.GID),
	})
	return nil
}
