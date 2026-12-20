// Command lab-policy-exchange-sync synchronizes exactly one trusted exchange
// binding from Keycloak. It is default-disabled: without an explicit strict
// true switch it performs no database, network or write action.
package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"strconv"
	"strings"
	"time"

	"lab.internal/lab-policy/internal/exchangesync"
)

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, "lab-policy-exchange-sync:", err)
		os.Exit(1)
	}
}

func run() error {
	enabled, err := parseStrictBoolEnv("LAB_EXCHANGE_SYNC_ENABLED")
	if err != nil {
		return err
	}
	if !enabled {
		return json.NewEncoder(os.Stdout).Encode(exchangesync.State{SyncEnabled: false, Status: "disabled"})
	}
	policyURL := strings.TrimSpace(os.Getenv("LAB_EXCHANGE_SYNC_POLICY_URL"))
	if policyURL == "" {
		policyURL = strings.TrimSpace(os.Getenv("LAB_POLICY_INTERNAL_URL"))
	}
	if policyURL == "" {
		return errors.New("LAB_EXCHANGE_SYNC_POLICY_URL or LAB_POLICY_INTERNAL_URL is required")
	}
	policyToken := strings.TrimSpace(os.Getenv("LAB_EXCHANGE_SYNC_POLICY_TOKEN"))
	token := strings.TrimSpace(os.Getenv("LAB_EXCHANGE_SYNC_TOKEN"))
	if token == "" {
		if file := strings.TrimSpace(os.Getenv("LAB_EXCHANGE_SYNC_TOKEN_FILE")); file != "" {
			raw, err := os.ReadFile(file)
			if err != nil {
				return fmt.Errorf("read Keycloak token file: %w", err)
			}
			token = strings.TrimSpace(string(raw))
		}
	}
	timeout := 5 * time.Second
	if raw := strings.TrimSpace(os.Getenv("LAB_EXCHANGE_SYNC_TIMEOUT_MS")); raw != "" {
		ms, err := strconv.Atoi(raw)
		if err != nil || ms < 1 || ms > 120000 {
			return errors.New("LAB_EXCHANGE_SYNC_TIMEOUT_MS must be 1..120000")
		}
		timeout = time.Duration(ms) * time.Millisecond
	}
	cfg := exchangesync.Config{
		Enabled: true, Issuer: strings.TrimSpace(os.Getenv("LAB_EXCHANGE_SYNC_ISSUER")),
		Subject: strings.TrimSpace(os.Getenv("LAB_EXCHANGE_SYNC_SUBJECT")), StorageID: strings.TrimSpace(os.Getenv("LAB_EXCHANGE_SYNC_STORAGE_ID")),
		Group: strings.TrimSpace(os.Getenv("LAB_EXCHANGE_SYNC_GROUP")), AdminURL: strings.TrimSpace(os.Getenv("LAB_EXCHANGE_SYNC_KEYCLOAK_ADMIN_URL")),
		Token: token, Timeout: timeout,
	}
	if err := cfg.Validate(); err != nil {
		_ = json.NewEncoder(os.Stdout).Encode(exchangesync.State{SyncEnabled: true, Status: "blocked", Reason: "config_invalid"})
		return err
	}
	ctx, cancel := context.WithTimeout(context.Background(), 2*timeout+2*time.Second)
	defer cancel()
	backend := &exchangesync.PolicyHTTP{BaseURL: policyURL, Token: policyToken}
	state, syncErr := exchangesync.New(cfg).SyncBackend(ctx, backend)
	if err := json.NewEncoder(os.Stdout).Encode(state); err != nil {
		return err
	}
	if syncErr != nil || state.Status == "blocked" {
		if syncErr != nil {
			return syncErr
		}
		return errors.New(state.Reason)
	}
	return nil
}

func parseStrictBoolEnv(name string) (bool, error) {
	raw, ok := os.LookupEnv(name)
	if !ok || raw == "" {
		return false, nil
	}
	switch raw {
	case "true":
		return true, nil
	case "false":
		return false, nil
	default:
		return false, fmt.Errorf("%s must be strict true or false", name)
	}
}
