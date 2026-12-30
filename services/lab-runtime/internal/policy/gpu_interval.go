package policy

import "time"

// GPUInterval describes the actual application container. Pod creation,
// scheduling and an init container's lifetime are not execution evidence.
type GPUInterval struct {
	StartedAt  time.Time  `json:"started_at"`
	FinishedAt *time.Time `json:"finished_at,omitempty"`
}

// Optional simulation data must never prevent the original status report.
// A short job can finish entirely between two reconciliations.
func ContainerInterval(state map[string]any) *GPUInterval {
	running, _ := state["running"].(map[string]any)
	ended, _ := state["terminated"].(map[string]any)
	if (running == nil) == (ended == nil) || state["waiting"] != nil {
		return nil
	}
	row := running
	if ended != nil {
		row = ended
	}
	raw, _ := row["startedAt"].(string)
	start, err := time.Parse(time.RFC3339Nano, raw)
	if err != nil || start.IsZero() {
		return nil
	}
	v := &GPUInterval{StartedAt: start}
	if ended != nil {
		raw, _ = row["finishedAt"].(string)
		finish, err := time.Parse(time.RFC3339Nano, raw)
		if err != nil || finish.Before(start) {
			return nil
		}
		v.FinishedAt = &finish
	}
	return v
}
