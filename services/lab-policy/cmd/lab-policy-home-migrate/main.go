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

	"lab.internal/lab-policy/internal/store"
)

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, "home-migrate:", err)
		os.Exit(1)
	}
}

func run() error {
	cmd, err := parse(os.Args[1:])
	if errors.Is(err, flag.ErrHelp) {
		fmt.Println(usage)
		return nil
	}
	if err != nil {
		return err
	}
	dsn := os.Getenv("LAB_POLICY_DATABASE_URL")
	if dsn == "" {
		return errors.New("LAB_POLICY_DATABASE_URL is required")
	}
	open := store.OpenExisting
	switch cmd.name {
	case "plan", "status":
		open = store.OpenReadOnly
	case "migrate":
		open = store.Open
	}
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Minute)
	defer cancel()
	st, err := open(ctx, dsn)
	if err != nil {
		// Driver configuration errors may contain a connection string.
		return errors.New("database connection or schema preparation failed")
	}
	defer st.Close()
	return cmd.execute(ctx, st)
}

func (cmd command) execute(ctx context.Context, st *store.PG) error {
	owner, actor, target := cmd.owner, cmd.actor, cmd.target
	if cmd.name == "begin" || cmd.name == "switch" || cmd.name == "abort" {
		ok, err := st.IsAdmin(ctx, actor)
		if err != nil {
			return fmt.Errorf("verify administrator identity: %w", err)
		}
		if !ok {
			return errors.New("the operator (--actor, default owner) is not a Lab administrator")
		}
	}
	switch cmd.name {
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
		m, err := st.BeginHomeMigrationAudited(ctx, owner, target, actor, cmd.reason, time.Now().UTC())
		if err != nil {
			return err
		}
		return printJSON(m)
	case "switch":
		h, err := st.SwitchHomeMigrationAudited(ctx, owner, target, actor, cmd.reason, time.Now().UTC())
		if err != nil {
			return err
		}
		return printJSON(h)
	case "migrate":
		// Explicit schema preparation; plan/status never call this.
		return printJSON(map[string]any{"schema": "ready"})
	case "abort":
		m, err := st.AbortHomeMigrationAudited(ctx, owner, cmd.reason, actor, time.Now().UTC())
		if err != nil {
			return err
		}
		return printJSON(m)
	default:
		return errors.New(usage)
	}
}

func printJSON(v any) error { return json.NewEncoder(os.Stdout).Encode(v) }
