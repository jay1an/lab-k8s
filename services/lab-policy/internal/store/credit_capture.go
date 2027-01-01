package store

import (
	"context"
	"errors"
	"log/slog"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgconn"

	"lab.internal/lab-policy/internal/credits"
	"lab.internal/lab-policy/internal/model"
)

// The primary transaction has already decided admission, cancellation or
// release. A savepoint keeps simulation writes atomic with it, while a
// missing table or rejected observation must not disable compute.
func shadow(ctx context.Context, tx pgx.Tx, operation string, write func(pgx.Tx) error) {
	err := pgx.BeginFunc(ctx, tx, func(part pgx.Tx) error {
		// A maintenance lock on a shadow table must not turn a prompt
		// cancellation into a 30s HTTP timeout. A failed write rolls back
		// both the savepoint and its setting. Restore it on success too.
		var previous string
		if err := part.QueryRow(ctx, "SHOW lock_timeout").Scan(&previous); err != nil {
			return err
		}
		if _, err := part.Exec(ctx, "SET LOCAL lock_timeout = '100ms'"); err != nil {
			return err
		}
		if err := write(part); err != nil {
			return err
		}
		_, err := part.Exec(ctx, "SELECT set_config('lock_timeout',$1,true)", previous)
		return err
	})
	if err != nil {
		code := "write_failed"
		var pg *pgconn.PgError
		if errors.As(err, &pg) {
			code = pg.Code
		}
		slog.Warn("GPU simulation evidence unavailable", "operation", operation, "code", code)
	}
}

func openCreditRun(ctx context.Context, tx pgx.Tx, owner uuid.UUID, run credits.Run, ws, build *uuid.UUID) {
	if run.Cards < 1 {
		return
	}
	rate, version := credits.Rate(run.GPUType)
	shadow(ctx, tx, "dispatch", func(s pgx.Tx) error {
		_, err := s.Exec(ctx, `INSERT INTO gpu_credit_runs
            (source,run_id,owner_id,workspace_id,build_id,gpu_type_id,cards,rate_version,points_per_hour,
            period,opened_at,max_seconds,queue_seconds,node_count)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14)
            ON CONFLICT (source,run_id) DO NOTHING`,
			run.Source, run.ID, owner, ws, build, run.GPUType, run.Cards, version, rate, credits.Month(run.Opened), run.Opened, run.MaxSeconds, run.QueueSeconds, max(1, run.NodeCount))
		return err
	})
}

func closeCreditRun(ctx context.Context, tx pgx.Tx, source string, id uuid.UUID, now time.Time, outcome string) {
	shadow(ctx, tx, "close", func(s pgx.Tx) error {
		_, err := s.Exec(ctx, `UPDATE gpu_credit_runs SET closed_at=GREATEST(opened_at,$3),outcome=$4
            WHERE source=$1 AND run_id=$2 AND closed_at IS NULL`, source, id, now, outcome)
		return err
	})
}

// Validate optional evidence independently from the lifecycle message.
// A lost or incompatible sample must never reject a legitimate stop.
// Kubernetes timestamps may have only second precision on the node.
func captureSpan(ctx context.Context, tx pgx.Tx, source string, id uuid.UUID, pod string, interval *model.GPUInterval, now time.Time) {
	captureMember(ctx, tx, source, id, pod, interval, now, 0)
}

func captureMember(ctx context.Context, tx pgx.Tx, source string, id uuid.UUID, pod string, interval *model.GPUInterval, now time.Time, rank int) {
	if interval == nil || pod == "" || len(pod) > 128 {
		return
	}
	start, end := interval.StartedAt, interval.FinishedAt
	if start.IsZero() || start.After(now) || (end != nil && (end.Before(start) || end.After(now.Add(3*time.Second)))) {
		return
	}
	shadow(ctx, tx, "observation", func(s pgx.Tx) error {
		_, err := s.Exec(ctx, `INSERT INTO gpu_credit_spans AS span(source,run_id,pod_uid,started_at,confirmed_at,ended_at,node_rank)
             SELECT source,run_id,$3,$4,$5,$6,$7 FROM gpu_credit_runs
             WHERE source=$1 AND run_id=$2 AND closed_at IS NULL AND opened_at<=$4::timestamptz+interval '3 seconds'
             ON CONFLICT (source,run_id,pod_uid,started_at) DO UPDATE
             SET confirmed_at=excluded.confirmed_at, ended_at=excluded.ended_at
             WHERE span.ended_at IS NULL AND excluded.confirmed_at>=span.confirmed_at
               AND (excluded.ended_at IS NOT NULL OR excluded.confirmed_at>=span.confirmed_at+interval '15 seconds')`,
			source, id, pod, start, now, end, rank)
		return err
	})
}

func captureWorkspace(ctx context.Context, tx pgx.Tx, r *model.Reservation, o Observation) {
	cards := r.Spec.GPUStandard + r.Spec.GPUPremium
	if cards == 0 || o.GPUStandard+o.GPUPremium != cards || o.GPUInterval == nil || o.ObservedAt.After(time.Now().Add(5*time.Second)) {
		return
	}
	if o.State != "running" && ((o.State != "succeeded" && o.State != "failed") || o.GPUInterval.FinishedAt == nil) {
		return
	}
	captureSpan(ctx, tx, "workspace", r.ID, o.ObjectUID, o.GPUInterval, o.ObservedAt)
}

func closeWorkspace(ctx context.Context, tx pgx.Tx, r *model.Reservation, now time.Time, reason model.ReleaseReason) {
	if r.Spec.GPUStandard+r.Spec.GPUPremium == 0 {
		return
	}
	outcome := "stopped"
	switch reason {
	case model.ReleaseNeverCreated:
		outcome = "not_started"
	case model.ReleaseBuildFailed:
		outcome = "platform_failure"
	}
	closeCreditRun(ctx, tx, "workspace", r.ID, now, outcome)
}

func captureTraining(ctx context.Context, tx pgx.Tx, p *model.TrainingPlan, r model.TrainingReport, now time.Time) {
	if p.Phase != "train" || r.PodUID == nil || r.GPUInterval == nil {
		return
	}
	if r.Event != "running" && ((r.Event != "completed" && r.Event != "failed") || r.GPUInterval.FinishedAt == nil) {
		return
	}
	captureMember(ctx, tx, "training", p.ID, r.PodUID.String(), r.GPUInterval, now, r.NodeRank)
}

// One dispatch per training ID. CPU preparation has a different phase and
// never opens a run. Close on an accepted stop, not on later retirement.
func trainingCredits(ctx context.Context, tx pgx.Tx, old, p *model.TrainingPlan, now time.Time) {
	if p.Phase != "train" {
		return
	}
	if old.Phase != "train" {
		wait := 0
		if p.ReadyAt != nil {
			wait = max(0, int(now.Sub(*p.ReadyAt)/time.Second))
		}
		openCreditRun(ctx, tx, p.Owner, credits.Run{Source: "training", ID: p.ID, GPUType: p.Charge().GPUTypeID,
			Cards: p.Spec.Cards(), NodeCount: p.Spec.Hosts(), Opened: now, MaxSeconds: p.PhaseSeconds, QueueSeconds: wait}, nil, nil)
	}
	if p.Status != "stopping" || old.Status == "stopping" {
		return
	}
	outcome := "platform_failure"
	switch {
	case p.Outcome == "succeeded":
		outcome = "completed"
	case p.Reason == "script_error" || p.Reason == "oom":
		outcome = "script_error"
	case p.Reason == "deadline":
		outcome = "deadline"
	case p.Reason == "user_cancelled":
		outcome = "cancelled"
		if p.StartedAt == nil {
			outcome = "not_started"
		}
	}
	closeCreditRun(ctx, tx, "training", p.ID, now, outcome)
}
