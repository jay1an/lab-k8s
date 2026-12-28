package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

const usage = `usage: lab-policy-home-migrate COMMAND --owner UUID [--actor UUID] [--reason TEXT]
  plan, status    inspect the existing database
  begin, switch   require --target FILE and a Lab administrator
  abort           cancel an eligible migration as a Lab administrator
  migrate         explicitly apply the database schema`

type command struct {
	name         string
	owner, actor uuid.UUID
	reason       string
	target       store.HomeMigrationTarget
}

// Finish all local checks before reading credentials or opening a connection.
func parse(args []string) (command, error) {
	var cmd command
	if len(args) == 0 {
		return cmd, errors.New(usage)
	}
	cmd.name = args[0]
	switch cmd.name {
	case "help", "-h", "--help":
		return cmd, flag.ErrHelp
	case "migrate", "plan", "status", "begin", "switch", "abort":
	default:
		return cmd, errors.New(usage)
	}
	flags := flag.NewFlagSet(cmd.name, flag.ContinueOnError)
	flags.SetOutput(io.Discard)
	owner := flags.String("owner", "", "owner Coder UUID")
	actor := flags.String("actor", "", "operator Coder UUID; defaults to owner")
	target := flags.String("target", "", "private JSON migration target file")
	flags.StringVar(&cmd.reason, "reason", "", "operation note or abort reason")
	if err := flags.Parse(args[1:]); err != nil {
		return cmd, err
	}
	if flags.NArg() != 0 {
		return cmd, errors.New(usage)
	}
	id, err := uuid.Parse(*owner)
	if err != nil || id == uuid.Nil {
		return cmd, errors.New("--owner must be a nonzero UUID")
	}
	cmd.owner, cmd.actor = id, id
	if *actor != "" {
		cmd.actor, err = uuid.Parse(*actor)
		if err != nil || cmd.actor == uuid.Nil {
			return cmd, errors.New("--actor must be a nonzero UUID")
		}
	}
	if cmd.name != "begin" && cmd.name != "switch" {
		if *target != "" {
			return cmd, errors.New("--target is only used for begin and switch")
		}
		return cmd, nil
	}
	if *target == "" {
		return cmd, fmt.Errorf("%s requires --target", cmd.name)
	}
	raw, err := os.ReadFile(*target)
	if err != nil {
		return cmd, fmt.Errorf("read target: %w", err)
	}
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(&cmd.target); err != nil || decoder.Decode(new(any)) != io.EOF {
		return cmd, errors.New("expected a single migration target object")
	}
	if !cmd.target.Valid() || cmd.target.Claim != model.HomeClaim(cmd.owner) {
		return cmd, errors.New("invalid migration target or owner claim")
	}
	return cmd, nil
}
