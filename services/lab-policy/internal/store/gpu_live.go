package store

import (
	"context"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/gpuhistory"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/resources"
)

// Only this projection can leave the server. The collected Pod UID and other
// matching fields do not belong in the administrator's HTTP response.
type GPUUser struct {
	Username    string `json:"username"`
	DisplayName string `json:"display_name"`
}

type GPUWait struct {
	GPUUser
	Cards    int        `json:"cards"`
	QueuedAt *time.Time `json:"queued_at"`
	Reason   string     `json:"reason"`
}

type GPUOccupant struct {
	GPUUser
	Source  string `json:"source"`
	binding gpuhistory.Binding
}

// HistoryBinding is used only for secure aggregation, never serialized in a live response.
func (o *GPUOccupant) HistoryBinding() *gpuhistory.Binding {
	if o == nil {
		return nil
	}
	b := o.binding
	return &b
}

// GPUActivity is independent of the simulation ledger. An execution can
// hold a device even when the ledger is unavailable or already closed.
type GPUActivity struct {
	Queue []GPUWait
	pods  map[string]livePod
}

type livePod struct {
	resources.GPUPod
	user  GPUOccupant
	hosts int
}

// Occupant requires the snapshot and the current Runtime instance to agree
// on all identity fields. The workspace observer does not report a node;
// its location is confirmed by the inventory and the device assignment.
func (a GPUActivity) Occupant(p resources.GPUPod) *GPUOccupant {
	entry, ok := a.pods[p.PodUID]
	if !ok || entry.PodUID == "" || p.Node == "" || p.GPUCards < 1 {
		return nil
	}
	if entry.user.Source == "workspace" {
		entry.Node = p.Node
	}
	if entry.GPUPod != p {
		return nil
	}
	return &entry.user
}

func (s *PG) GPUActivity(ctx context.Context, now time.Time) (GPUActivity, error) {
	return s.gpuActivity(ctx, now, true)
}

func (s *PG) GPUAssignments(ctx context.Context, now time.Time) (GPUActivity, error) {
	return s.gpuActivity(ctx, now, false)
}

func (s *PG) gpuActivity(ctx context.Context, now time.Time, queue bool) (GPUActivity, error) {
	v := GPUActivity{Queue: []GPUWait{}, pods: map[string]livePod{}}
	err := s.readSnapshot(ctx, func(tx pgx.Tx) error {
		if queue {
			if err := v.readQueue(ctx, tx); err != nil {
				return err
			}
		}
		if err := v.readWorkspaces(ctx, tx, now); err != nil {
			return err
		}
		return v.readTraining(ctx, tx)
	})
	return v, err
}

// Ambiguous or conflicting evidence must not produce an attribution.
func (a *GPUActivity) record(owner uuid.UUID, item livePod) {
	if _, duplicate := a.pods[item.PodUID]; duplicate || item.Namespace != model.NamespaceFor(owner) {
		a.pods[item.PodUID] = livePod{}
		return
	}
	item.user.binding = gpuhistory.Binding{
		Owner: owner, Source: item.user.Source, Count: item.GPUCards,
		Execution: gpuhistory.Fingerprint(item.PodUID + "|" + item.TrainingID + "|" + item.BuildID + "|" + item.ReservationID),
	}
	if item.hosts == 2 {
		item.user.binding.Group = gpuhistory.Fingerprint("training/" + item.TrainingID)
	}
	a.pods[item.PodUID] = item
}

// Require a recent running observation matching the current reservation
// and binding. A historical credit record is not evidence of live use.
func (a *GPUActivity) readWorkspaces(ctx context.Context, tx pgx.Tx, now time.Time) error {
	rows, err := tx.Query(ctx, `SELECT s.username,s.display_name,s.coder_user_id,o.object_uid,
            o.namespace, o.gpu_standard+o.gpu_premium,r.id::text,
            r.workspace_id::text,r.build_id::text,r.spec_revision::text
        FROM observations o
        JOIN reservations r ON r.id=o.reservation_id AND r.subject_id=o.coder_user_id
            AND r.workspace_id=o.workspace_id AND r.build_id=o.build_id AND r.spec_revision=o.spec_revision
        JOIN workspace_bindings b ON b.workspace_id=o.workspace_id AND b.coder_user_id=o.coder_user_id
            AND b.reservation_id=r.id AND b.build_id=r.build_id AND b.spec_revision=r.spec_revision
            AND b.namespace=o.namespace
        JOIN subjects s ON s.coder_user_id=r.subject_id
        WHERE r.state='COMMITTED' AND o.kind='pod' AND o.state='running'
            AND o.list_complete AND o.source='kubernetes' AND o.scan_id IS NOT NULL
            AND o.observed_at BETWEEN $1::timestamptz - interval '90 seconds' AND $1::timestamptz
            AND o.gpu_standard+o.gpu_premium>0
            AND o.gpu_standard=r.gpu_standard AND o.gpu_premium=r.gpu_premium`, now)
	if err != nil {
		return err
	}
	defer rows.Close()
	for rows.Next() {
		var item livePod
		var owner uuid.UUID
		if err := rows.Scan(&item.user.Username, &item.user.DisplayName, &owner, &item.PodUID, &item.Namespace, &item.GPUCards,
			&item.ReservationID, &item.WorkspaceID, &item.BuildID, &item.SpecRevision); err != nil {
			return err
		}
		item.user.Source = "workspace"
		a.record(owner, item)
	}
	return rows.Err()
}

// Each host must match its own Runtime-attested Pod and share of the total.
func (a *GPUActivity) readTraining(ctx context.Context, tx pgx.Tx) error {
	rows, err := tx.Query(ctx, `SELECT s.username,s.display_name,s.coder_user_id,t.pod_uid::text,
            t.cards,t.id::text,t.node,t.hosts
        FROM training_allocations t JOIN subjects s ON s.coder_user_id=t.owner_id
        WHERE t.pod_uid IS NOT NULL AND t.node<>''`)
	if err != nil {
		return err
	}
	defer rows.Close()
	for rows.Next() {
		var item livePod
		var owner uuid.UUID
		if err := rows.Scan(&item.user.Username, &item.user.DisplayName, &owner, &item.PodUID,
			&item.GPUCards, &item.TrainingID, &item.Node, &item.hosts); err != nil {
			return err
		}
		item.Namespace = model.NamespaceFor(owner)
		item.user.Source = "training"
		a.record(owner, item)
	}
	return rows.Err()
}

func (a *GPUActivity) readQueue(ctx context.Context, tx pgx.Tx) error {
	rows, err := tx.Query(ctx, `SELECT s.username,s.display_name,coalesce((t.spec->>'gpu_count')::int,1),t.ready_at,t.reason
        FROM training_jobs t JOIN subjects s ON s.coder_user_id=t.owner_id
        WHERE t.finished_at IS NULL AND t.status='queued' AND t.phase=''
        ORDER BY t.ready_at,t.created_at,t.id`)
	if err != nil {
		return err
	}
	defer rows.Close()
	for rows.Next() {
		var wait GPUWait
		if err := rows.Scan(&wait.Username, &wait.DisplayName, &wait.Cards, &wait.QueuedAt, &wait.Reason); err != nil {
			return err
		}
		switch wait.Reason {
		case "waiting_for_gpu", "waiting_for_node", "waiting_for_pair", "waiting_for_quota", "waiting_for_inventory",
			"waiting_for_node_cpu", "waiting_for_node_memory", "waiting_for_node_resources":
		default:
			wait.Reason = "scheduling"
		}
		a.Queue = append(a.Queue, wait)
	}
	return rows.Err()
}
