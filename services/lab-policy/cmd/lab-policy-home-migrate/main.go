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
	reason := fs.String("reason", "", "operation note/abort reason")
	actorStr := fs.String("actor", "", "operator Coder UUID; defaults to owner")
	_ = actorStr
	_ = fs.Parse(os.Args[2:])
	owner, err := uuid.Parse(*ownerStr)
	if err != nil {
		return errors.New("--owner must be a UUID")
	}
	actor, err := uuid.Parse(*actorStr)
	if *actorStr == "" {
		actor = owner
	} else if err != nil {
		return errors.New("--actor must be a UUID")
	}
	dsn := os.Getenv("LAB_POLICY_DATABASE_URL")
	if dsn == "" {
		return errors.New("LAB_POLICY_DATABASE_URL is required")
	}
	open := store.Open
	if cmd == "plan" || cmd == "status" {
		open = store.OpenReadOnly
	}
	st, err := open(context.Background(), dsn)
	if err != nil {
		return fmt.Errorf("open database (schema prepared? run migrate explicitly): %w", err)
	}
	defer st.Close()
	ctx := context.Background()
	if cmd == "begin" || cmd == "switch" || cmd == "abort" {
		ok, err := st.IsAdmin(ctx, actor)
		if err != nil {
			return fmt.Errorf("verify administrator identity: %w", err)
		}
		if !ok {
			return errors.New("the operator (--actor, default owner) is not a Lab administrator")
		}
	}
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
			return printJSON(map[string]any{"owner_id": owner, "workspace_id": nil,
				"home_claim": "", "state": "", "writes_blocked": false, "epoch": 0, "migration": nil})
		}
		if err != nil {
			return err
		}
		return printJSON(map[string]any{"owner_id": owner, "workspace_id": nil,
			"home_claim": m.Old.Claim, "state": m.State,
			"writes_blocked": m.State == "COPYING", "epoch": m.Revision,
			"target": m.Target, "old_home": m.Old, "note": m.Note,
			"switched_at": m.SwitchedAt, "updated_at": m.UpdatedAt, "migration": m})
	case "begin":
		if *targetFile == "" {
			return errors.New("begin requires --target")
		}
		m, err := st.BeginHomeMigrationAudited(ctx, owner, target, actor, *reason, time.Now().UTC())
		if err != nil {
			return err
		}
		return printJSON(m)
	case "switch":
		if *targetFile == "" {
			return errors.New("switch requires --target")
		}
		h, err := st.SwitchHomeMigrationAudited(ctx, owner, target, actor, *reason, time.Now().UTC())
		if err != nil {
			return err
		}
		return printJSON(h)
	case "migrate":
		// Explicit schema preparation; plan/status never call this.
		return printJSON(map[string]any{"schema": "ready"})
	case "abort":
		m, err := st.AbortHomeMigrationAudited(ctx, owner, *reason, actor, time.Now().UTC())
		if err != nil {
			return err
		}
		return printJSON(m)
	default:
		return errors.New("usage: home-migrate migrate|plan|status|begin|switch|abort --owner UUID [--target FILE] [--reason TEXT] [--actor UUID]")
	}
}

func printJSON(v any) error { return json.NewEncoder(os.Stdout).Encode(v) }
