// Package longhorn reads the standard Longhorn Backup objects through the
// existing Kubernetes client; no Longhorn SDK is pulled in.
package longhorn

import (
	"context"
	"fmt"
	"time"

	"lab.example.org/lab-runtime/internal/kube"
)

// Backup is the subset of a Longhorn Backup CR that the platform reports.
type Backup struct {
	Name         string    `json:"name"`
	VolumeName   string    `json:"volume_name"`
	State        string    `json:"state"`
	Progress     int       `json:"progress"`
	Error        string    `json:"error,omitempty"`
	LastSyncedAt time.Time `json:"last_synced_at,omitempty"`
}

var BackupResource = kube.GroupVersion("longhorn.io", "v1beta2", "backups")

// ParseBackups maps standard Backup CR objects. Physical snapshot usage is not
// file usage and is deliberately not included.
func ParseBackups(objects []map[string]any) []Backup {
	out := make([]Backup, 0, len(objects))
	for _, object := range objects {
		meta, _ := object["metadata"].(map[string]any)
		spec, _ := object["spec"].(map[string]any)
		status, _ := object["status"].(map[string]any)
		item := Backup{}
		item.Name, _ = meta["name"].(string)
		item.VolumeName, _ = spec["volumeName"].(string)
		item.State, _ = status["state"].(string)
		if progress, ok := status["progress"].(float64); ok {
			item.Progress = int(progress)
		}
		item.Error, _ = status["error"].(string)
		if raw, ok := status["lastSyncedAt"].(string); ok {
			item.LastSyncedAt, _ = time.Parse(time.RFC3339, raw)
		}
		out = append(out, item)
	}
	return out
}

// Observe lists the standard Backup CRs cluster-wide and returns their state.
// The caller maps this into the W2 backup DTO; no task is created here.
func Observe(ctx context.Context, client *kube.Client) ([]Backup, error) {
	objects, err := client.ListObjects(ctx, BackupResource, "", "")
	if err != nil {
		return nil, fmt.Errorf("list longhorn backups: %w", err)
	}
	return ParseBackups(objects), nil
}
