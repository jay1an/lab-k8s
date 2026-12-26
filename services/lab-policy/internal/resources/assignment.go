package resources

import (
	"encoding/json"
	"time"
)

// GPUPod ties an allocation to one runtime object. These internal identifiers
// must not be copied into a public resource snapshot.
type GPUPod struct {
	TrainingID    string `json:"training_id"`
	Node          string `json:"node"`
	PodUID        string `json:"pod_uid"`
	Namespace     string `json:"namespace"`
	WorkspaceID   string `json:"workspace_id"`
	BuildID       string `json:"build_id"`
	ReservationID string `json:"reservation_id"`
	SpecRevision  string `json:"spec_revision"`
	GPUCards      int64  `json:"gpu_cards"`
}

type CardAssignment struct {
	GPUUUID    string `json:"gpu_uuid"`
	Allocation string `json:"allocation"`
	Pod        *struct {
		Namespace string `json:"namespace"`
		Name      string `json:"name"`
		UID       string `json:"uid"`
		Container string `json:"container"`
	} `json:"pod"`
}

// ReadAssignments keeps unknown or repeated GPU UUIDs out of the evidence.
// A bad optional document never makes the rest of inventory unreadable.
func ReadAssignments(raw json.RawMessage, now time.Time) (map[string]CardAssignment, time.Time) {
	var doc struct {
		ObservedAt time.Time        `json:"observed_at"`
		Status     string           `json:"status"`
		Items      []CardAssignment `json:"items"`
	}
	if err := json.Unmarshal(raw, &doc); err != nil || doc.Status != "fresh" || doc.ObservedAt.IsZero() ||
		doc.ObservedAt.After(now.Add(2*time.Minute)) || now.Sub(doc.ObservedAt) > 2*time.Minute {
		return nil, time.Time{}
	}
	cards := make(map[string]CardAssignment, len(doc.Items))
	for _, item := range doc.Items {
		key := item.GPUUUID
		if key == "" {
			continue
		}
		_, repeated := cards[key]
		if repeated || item.Allocation != "allocated" && item.Allocation != "unallocated" && item.Allocation != "unknown" {
			cards[key] = CardAssignment{Allocation: "unknown"}
			continue
		}
		if item.Allocation != "allocated" {
			item.Pod = nil
		}
		cards[key] = item
	}
	return cards, doc.ObservedAt
}
