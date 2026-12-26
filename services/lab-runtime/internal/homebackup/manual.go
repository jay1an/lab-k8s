package homebackup

import (
	"context"
	"fmt"
	"time"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

var longhornSnapshotRes = kube.GroupVersion("longhorn.io", "v1beta2", "snapshots")

// ManualClient deliberately has no patch, update or delete operation.
// Retries may resume their own immutable objects. They may never relabel
// an object to match a different owner or backup.
type ManualClient interface {
	GetObject(context.Context, kube.Resource, string, string) (map[string]any, bool, error)
	CreateObject(context.Context, kube.Resource, string, map[string]any) (map[string]any, error)
}

// ManualResult is zero while Longhorn is working. An API failure goes back
// to the control loop for retry, not into the user's backup history.
type ManualResult struct {
	Generation  string
	SnapshotAt  time.Time
	CompletedAt time.Time
	Failure     string
}

func failed(code string) (ManualResult, error) {
	return ManualResult{Failure: code}, nil
}

// AdvanceManual observes a single attempt. The caller supplies the current
// assignment and a context bounded by the storage lease.
func AdvanceManual(ctx context.Context, client ManualClient, namespace string, job policy.HomeBackupTask) (ManualResult, error) {
	target := ScanTarget{OwnerID: job.OwnerID, Namespace: policy.NamespaceFor(job.OwnerID), Claim: job.Claim}
	pvc, found, err := client.GetObject(ctx, homePVCResource, target.Namespace, job.Claim)
	if err != nil || !found {
		return ManualResult{}, err
	}
	pvName := stringAt(pvc, "spec", "volumeName")
	if pvName == "" || stringAt(pvc, "status", "phase") != "Bound" {
		return ManualResult{}, nil
	}
	if pvName != job.Volume {
		return failed("volume_changed")
	}
	pv, found, err := client.GetObject(ctx, homePVResource, "", pvName)
	if err != nil || !found {
		return ManualResult{}, err
	}
	handle := stringAt(pv, "spec", "csi", "volumeHandle")
	if handle == "" {
		return failed("volume_handle_missing")
	}
	volume, found, err := client.GetObject(ctx, longhornVolResource, namespace, handle)
	if err != nil || !found {
		return ManualResult{}, err
	}
	if err := checkHomeBinding(target, pvc, pv, volume); err != nil {
		return failed("home_binding_changed")
	}

	run := manualRun{namespace: namespace, owner: job.OwnerID, id: job.BackupID, handle: handle}
	snap, err := run.ensure(ctx, client, longhornSnapshotRes, run.snapshot())
	if err != nil {
		return ManualResult{}, err
	}
	if !run.matches(snap, run.snapshotName()) || stringAt(snap, "spec", "volume") != handle ||
		nestedValue(snap, "spec", "createSnapshot") != true || nestedValue(snap, "status", "markRemoved") == true {
		return failed("snapshot_mismatch")
	}
	if stringAt(snap, "status", "error") != "" {
		return failed("snapshot_failed")
	}
	if nestedValue(snap, "status", "readyToUse") != true {
		return ManualResult{}, nil
	}
	source, err := time.Parse(time.RFC3339, stringAt(snap, "status", "creationTime"))
	if err != nil || source.IsZero() {
		return failed("snapshot_time_missing")
	}

	backup, err := run.ensure(ctx, client, longhornBackupRes, run.backup())
	if err != nil {
		return ManualResult{}, err
	}
	return run.result(backup, source)
}

type manualRun struct {
	namespace, owner, id, handle string
}

const backupIDLabel = "lab.example/backup-id"

func (r manualRun) snapshotName() string { return "home-snap-" + r.id }
func (r manualRun) backupName() string   { return "home-backup-" + r.id }

func (r manualRun) labels() map[string]any {
	return map[string]any{project.OwnerIDLabel: r.owner, backupIDLabel: r.id}
}

func (r manualRun) object(kind, name string, spec map[string]any) map[string]any {
	return map[string]any{"apiVersion": "longhorn.io/v1beta2", "kind": kind,
		"metadata": map[string]any{"name": name, "namespace": r.namespace, "labels": r.labels()},
		"spec":     spec}
}

func (r manualRun) snapshot() map[string]any {
	return r.object("Snapshot", r.snapshotName(), map[string]any{
		"volume": r.handle, "createSnapshot": true, "labels": r.labels()})
}
func (r manualRun) backup() map[string]any {
	return r.object("Backup", r.backupName(), map[string]any{
		"snapshotName": r.snapshotName(), "backupMode": "incremental",
		"labels": map[string]any{backupIDLabel: r.id}})
}

func (r manualRun) ensure(ctx context.Context, client ManualClient, resource kube.Resource, obj map[string]any) (map[string]any, error) {
	name := stringAt(obj, "metadata", "name")
	existing, found, err := client.GetObject(ctx, resource, r.namespace, name)
	if err != nil || found {
		return existing, err
	}
	created, err := client.CreateObject(ctx, resource, r.namespace, obj)
	if kube.IsAlreadyExists(err) {
		// A prior request may have succeeded after the caller timed out.
		// Always inspect its actual identity on the next successful read.
		existing, found, err = client.GetObject(ctx, resource, r.namespace, name)
		if err == nil && !found {
			return nil, fmt.Errorf("backup object disappeared during creation")
		}
		return existing, err
	}
	return created, err
}

func (r manualRun) matches(obj map[string]any, name string) bool {
	return nestedValue(obj, "metadata", "deletionTimestamp") == nil &&
		stringAt(obj, "metadata", "name") == name && stringAt(obj, "metadata", "namespace") == r.namespace &&
		stringAt(obj, "metadata", "labels", project.OwnerIDLabel) == r.owner &&
		stringAt(obj, "metadata", "labels", backupIDLabel) == r.id &&
		stringAt(obj, "spec", "labels", backupIDLabel) == r.id
}

// Snapshot creation and Longhorn's backup-side snapshot timestamp may
// differ. Use the Snapshot itself for source time and the Backup for completion.
func (r manualRun) result(b map[string]any, source time.Time) (ManualResult, error) {
	if !r.matches(b, r.backupName()) || stringAt(b, "spec", "snapshotName") != r.snapshotName() ||
		stringAt(b, "spec", "backupMode") != "incremental" {
		return failed("backup_mismatch")
	}
	state := stringAt(b, "status", "state")
	if stringAt(b, "status", "error") != "" || state == "Error" || state == "Failed" {
		return failed("backup_failed")
	}
	if state != "Completed" || nestedValue(b, "status", "progress") != float64(100) ||
		stringAt(b, "status", "lastSyncedAt") == "" {
		return ManualResult{}, nil
	}
	if stringAt(b, "status", "volumeName") != r.handle || stringAt(b, "status", "backupTargetName") != backupTarget ||
		stringAt(b, "status", "snapshotName") != r.snapshotName() || stringAt(b, "status", "labels", backupIDLabel) != r.id {
		return failed("backup_mismatch")
	}
	completed, err := time.Parse(time.RFC3339, stringAt(b, "status", "backupCreatedAt"))
	if err != nil || completed.Before(source) {
		return failed("backup_time_invalid")
	}
	return ManualResult{Generation: "longhorn/" + r.backupName(), SnapshotAt: source, CompletedAt: completed}, nil
}
