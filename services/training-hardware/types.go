// Package hardware defines the training contract shared by Policy and Runtime.
// It has no storage, network or cluster dependencies. Each binary embeds and
// checks its own copy of the approved catalogue at build/release time.
package hardware

import "time"

type TrainingProfile struct {
	GPUTypeID   string `json:"gpu_type_id"`
	GPUTier     string `json:"gpu_tier"`
	Product     string `json:"product"`
	NodeModel   string `json:"node_model"`
	Compute     string `json:"compute_capability"`
	NominalGiB  int    `json:"nominal_memory_gib"`
	VisibleMiB  int    `json:"visible_memory_mib"`
	MaxCards    int    `json:"max_cards"`
	Environment string `json:"environment"`
	ImageDigest string `json:"image_digest"`
	Python      string `json:"python"`
	Torch       string `json:"pytorch"`
	CUDA        string `json:"cuda"`
	CuDNN       string `json:"cudnn"`
}

// TrainingPlacement is immutable after dispatch, except for the runtime's
// confirmation that the Pod actually landed on the selected node.
type TrainingPlacement struct {
	TrainingProfile
	Node       string    `json:"node"`
	Driver     string    `json:"driver"`
	DriverCUDA string    `json:"driver_cuda"`
	ObservedAt time.Time `json:"observed_at"`
	Confirmed  bool      `json:"confirmed"`
}
