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
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/signal"
	"syscall"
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
	GPU *struct {
		TypeID             string            `json:"type_id"`
		Count              int               `json:"count"`
		NodeSelector       map[string]string `json:"node_selector"`
		VisibleMemoryBytes int64             `json:"visible_memory_bytes"`
		NominalMemoryBytes int64             `json:"nominal_memory_bytes"`
		WholeCard          bool              `json:"whole_card"`
		MixedCardNode      bool              `json:"mixed_card_node"`
	} `json:"gpu"`
	SSD *struct {
		SpaceID string `json:"space_id"`
		Claim   string `json:"claim"`
		PV      string `json:"pv"`
		Status  string `json:"status"`
		UID     *int   `json:"uid"`
		GID     *int   `json:"gid"`
	} `json:"ssd"`
	PersonalImageID      string `json:"personal_image_id"`
	PersonalImageRef     string `json:"personal_image_ref"`
	PersonalImageJupyter bool   `json:"personal_image_jupyter"`
	Exchange             *struct {
		StorageID     string `json:"storage_id"`
		Claim         string `json:"claim"`
		PosixUID      int    `json:"posix_uid"`
		CapacityBytes int64  `json:"capacity_bytes"`
		Generation    int64  `json:"generation"`
		Phase         string `json:"phase"`
	} `json:"exchange"`
	Code    string `json:"code"`
	Message string `json:"message"`
	Reason  string `json:"reason"`
	Details struct {
		Reason string `json:"reason"`
	} `json:"details"`
}

func durationEnv(name string, def time.Duration) time.Duration {
	v := os.Getenv(name)
	if v == "" {
		return def
	}
	ms, err := time.ParseDuration(v + "ms")
	if err != nil || ms < 10*time.Millisecond || ms > 10*time.Minute {
		return def
	}
	return ms
}

func main() {
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	if err := run(ctx); err != nil {
		fmt.Fprintln(os.Stderr, "lab-policy-helper:", err)
		os.Exit(1)
	}
}

func run(ctx context.Context) error {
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
	client := &http.Client{Timeout: 4 * time.Second}
	retryWindow := durationEnv("LAB_POLICY_RETRY_WINDOW_MS", 90*time.Second)
	initialDelay := durationEnv("LAB_POLICY_RETRY_INITIAL_MS", 2*time.Second)
	totalCtx, cancel := context.WithTimeout(ctx, retryWindow)
	defer cancel()
	timeoutErr := func() error {
		return fmt.Errorf("等待上一次实例释放超时（%s）：仍然返回 previous_instance_still_live，请稍后重试或联系管理员", retryWindow)
	}
	delay := initialDelay
	var out []byte
	var statusCode int
	for {
		if totalCtx.Err() != nil {
			if ctx.Err() != nil {
				return fmt.Errorf("操作已取消")
			}
			return timeoutErr()
		}
		req, err := http.NewRequestWithContext(totalCtx, http.MethodPost, base+"/internal/v1/workspaces/admit", bytes.NewReader(body))
		if err != nil {
			return err
		}
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set("Authorization", "Bearer "+token)
		resp, err := client.Do(req)
		if err != nil {
			if ctx.Err() != nil {
				return fmt.Errorf("操作已取消")
			}
			if totalCtx.Err() != nil {
				return timeoutErr()
			}
			return fmt.Errorf("lab policy is unavailable: %w", err)
		}
		out, _ = io.ReadAll(io.LimitReader(resp.Body, 1<<20))
		_ = resp.Body.Close()
		statusCode = resp.StatusCode
		if statusCode == http.StatusOK {
			break
		}
		var e response
		decodeErr := json.Unmarshal(out, &e)
		if statusCode == http.StatusConflict && decodeErr == nil && e.Code == "CONFLICT" && e.Details.Reason == "previous_instance_still_live" {
			remaining := retryWindow
			if deadline, ok := totalCtx.Deadline(); ok {
				remaining = time.Until(deadline)
			}
			if remaining <= 0 {
				return timeoutErr()
			}
			wait := delay
			if wait > remaining {
				wait = remaining
			}
			fmt.Fprintf(os.Stderr, "lab-policy-helper: 上一次实例仍在释放（previous_instance_still_live），%s 后重试...\n", wait.Round(time.Millisecond))
			timer := time.NewTimer(wait)
			select {
			case <-ctx.Done():
				timer.Stop()
				return fmt.Errorf("操作已取消")
			case <-totalCtx.Done():
				timer.Stop()
				if ctx.Err() != nil {
					return fmt.Errorf("操作已取消")
				}
				return timeoutErr()
			case <-timer.C:
			}
			if delay < 5*time.Second {
				delay *= 2
				if delay > 5*time.Second {
					delay = 5 * time.Second
				}
			}
			continue
		}
		if e.Code != "" {
			return fmt.Errorf("%s: %s", e.Code, e.Message)
		}
		return fmt.Errorf("lab policy returned %d: %s", statusCode, bytes.TrimSpace(out))
	}
	var r response
	if err := json.Unmarshal(out, &r); err != nil {
		return fmt.Errorf("decode response: %w", err)
	}
	// external data sources require a JSON object whose values are all strings.
	if !r.Allow {
		return fmt.Errorf("admission refused this build (reservation %s)", r.Reservation.ID)
	}
	selectorJSON := "{}"
	if r.GPU != nil {
		if r.GPU.TypeID == "" || r.GPU.Count < 1 || len(r.GPU.NodeSelector) == 0 ||
			r.GPU.VisibleMemoryBytes <= 0 || !r.GPU.WholeCard || r.GPU.MixedCardNode {
			return fmt.Errorf("admission returned incomplete GPU constraints")
		}
		raw, err := json.Marshal(r.GPU.NodeSelector)
		if err != nil {
			return fmt.Errorf("encode GPU selector: %w", err)
		}
		selectorJSON = string(raw)
	}
	gpuType, gpuCount, gpuVisible, gpuNominal, gpuWhole, gpuMixed := "", "0", "0", "0", "false", "false"
	if r.GPU != nil {
		gpuType = r.GPU.TypeID
		gpuCount = fmt.Sprintf("%d", r.GPU.Count)
		gpuVisible = fmt.Sprintf("%d", r.GPU.VisibleMemoryBytes)
		gpuNominal = fmt.Sprintf("%d", r.GPU.NominalMemoryBytes)
		gpuWhole = fmt.Sprintf("%t", r.GPU.WholeCard)
		gpuMixed = fmt.Sprintf("%t", r.GPU.MixedCardNode)
	}
	ssdClaim, ssdReady, ssdPV, ssdUID, ssdGID := "", "false", "", "", ""
	if r.SSD != nil && r.SSD.Status == "READY" {
		ssdClaim, ssdReady, ssdPV = r.SSD.Claim, "true", r.SSD.PV
		if r.SSD.UID != nil {
			ssdUID = fmt.Sprintf("%d", *r.SSD.UID)
		}
		if r.SSD.GID != nil {
			ssdGID = fmt.Sprintf("%d", *r.SSD.GID)
		}
	}
	exReady, exClaim, exStorage, exGeneration := "false", "", "", ""
	if r.Exchange != nil && r.Exchange.Phase == "ready" {
		if !validExchangeStorage(r.Exchange.StorageID) || r.Exchange.Claim != "exchange-"+r.Exchange.StorageID || r.Exchange.Generation < 1 {
			return fmt.Errorf("admission returned incomplete exchange constraints")
		}
		exReady, exClaim, exStorage, exGeneration = "true", r.Exchange.Claim, r.Exchange.StorageID, fmt.Sprintf("%d", r.Exchange.Generation)
	}
	if r.PersonalImageID != "" && r.PersonalImageRef == "" {
		return fmt.Errorf("admission returned personal image id without trusted image reference")
	}
	result := map[string]string{
		"allow":                    "true",
		"reservation_id":           r.Reservation.ID,
		"spec_revision":            fmt.Sprintf("%d", r.SpecRevision),
		"build_id":                 r.BuildID,
		"namespace":                r.Namespace,
		"home_claim":               r.HomeClaim,
		"home_volume":              r.HomeVolume,
		"uid":                      fmt.Sprintf("%d", r.UID),
		"gid":                      fmt.Sprintf("%d", r.GID),
		"gpu_type_id":              gpuType,
		"gpu_count":                gpuCount,
		"gpu_node_selector_json":   selectorJSON,
		"gpu_visible_memory_bytes": gpuVisible,
		"gpu_nominal_memory_bytes": gpuNominal,
		"gpu_whole_card":           gpuWhole,
		"gpu_mixed_card_node":      gpuMixed,
		"ssd_claim":                ssdClaim,
		"ssd_ready":                ssdReady,
		"ssd_pv":                   ssdPV,
		"ssd_uid":                  ssdUID,
		"ssd_gid":                  ssdGID,
		"exchange_ready":           exReady,
		"exchange_claim":           exClaim,
		"exchange_storage_id":      exStorage,
		"exchange_generation":      exGeneration,
		"personal_image_id":        r.PersonalImageID,
		"personal_image_ref":       r.PersonalImageRef,
		"personal_image_jupyter":   fmt.Sprintf("%t", r.PersonalImageJupyter),
	}
	if err := json.NewEncoder(os.Stdout).Encode(result); err != nil {
		return err
	}
	return nil
}

func validExchangeStorage(v string) bool {
	if len(v) != 32 {
		return false
	}
	for _, c := range v {
		if !(c >= '0' && c <= '9' || c >= 'a' && c <= 'f') {
			return false
		}
	}
	return true
}
