package model

import "github.com/google/uuid"

// The primary uses TrainingPlan.JobUID and PodUID like a single-host run.
// The second member is bound only after Policy receives the coordinator's
// verified Pod IP. This record is never included in public job responses.
type TrainingPair struct {
	LeaderIP string            `json:"leader_ip,omitempty"`
	JobUID   *uuid.UUID        `json:"job_uid,omitempty"`
	PodUID   *uuid.UUID        `json:"pod_uid,omitempty"`
	Members  [2]TrainingMember `json:"members"`
}

type TrainingMember struct {
	Status  string `json:"status,omitempty"`
	LogTail string `json:"log_tail,omitempty"`
}
