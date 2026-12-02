// Command lab-policy-home-migrate is a controlled, one-shot admin migration
// tool for a legacy NFS Home -> Longhorn Home. It is not a public API.
package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/store"
)

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, "home-migrate:", err)
		os.Exit(1)
	}
}

func run() error {
	cmd := ""
	if len(os.Args) > 1 {
		cmd = os.Args[1]
	}
	fs := flag.NewFlagSet(cmd, flag.ExitOnError)
	ownerStr := fs.String("owner", "", "owner Coder UUID")
	targetFile := fs.String("target", "", "private JSON migration target file")
	reason := fs.String("reason", "", "abort reason")
	_ = fs.Parse(os.Args[2:])
	owner, err := uuid.Parse(*ownerStr)
	if err != nil {
		return errors.New("--owner must be a UUID")
	}
	dsn := os.Getenv("LAB_POLICY_DATABASE_URL")
	if dsn == "" {
		return errors.New("LAB_POLICY_DATABASE_URL is required")
	}
	st, err := store.Open(context.Background(), dsn)
	if err != nil {
		return err
	}
	defer st.Close()
	ctx := context.Background()
	var target store.HomeMigrationTarget
	if *targetFile != "" {
		raw, err := os.ReadFile(*targetFile)
		if err != nil {
			return fmt.Errorf("read target: %w", err)
		}
		if err := json.Unmarshal(raw, &target); err != nil {
			return fmt.Errorf("parse target: %w", err)
		}
	}
	switch cmd {
	case "plan":
		out, err := st.PlanHomeMigration(ctx, owner)
		if err != nil {
			return err
		}
		return printJSON(out)
	case "status":
		m, err := st.GetHomeMigration(ctx, owner)
		if errors.Is(err, store.ErrNotFound) {
			return printJSON(map[string]any{"owner_id": owner, "migration": nil})
		}
		if err != nil {
			return err
		}
		return printJSON(m)
	case "begin":
		if *targetFile == "" {
			return errors.New("begin requires --target")
		}
		m, err := st.BeginHomeMigration(ctx, owner, target, time.Now().UTC())
		if err != nil {
			return err
		}
		return printJSON(m)
	case "switch":
		if *targetFile == "" {
			return errors.New("switch requires --target")
		}
		h, err := st.SwitchHomeMigration(ctx, owner, target, time.Now().UTC())
		if err != nil {
			return err
		}
		return printJSON(h)
	case "abort":
		m, err := st.AbortHomeMigration(ctx, owner, *reason, time.Now().UTC())
		if err != nil {
			return err
		}
		return printJSON(m)
	default:
		return errors.New("usage: home-migrate plan|status|begin|switch|abort --owner UUID [--target FILE] [--reason TEXT]")
	}
}

func printJSON(v any) error { return json.NewEncoder(os.Stdout).Encode(v) }
