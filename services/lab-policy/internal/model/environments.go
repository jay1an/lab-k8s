package model

import (
	"time"

	"github.com/google/uuid"
)

// GPUType is a verified hardware type; capacity_known=false has no usable number.
type GPUType struct {
	TypeID                string            `json:"type_id"`
	Vendor                string            `json:"vendor"`
	ProductName           string            `json:"product_name"`
	MemoryBytes           int64             `json:"memory_bytes"`
	NominalMemoryBytes    int64             `json:"nominal_memory_bytes"`
	VisibleMemoryBytes    int64             `json:"visible_memory_bytes"`
	Tier                  string            `json:"tier"`
	WholeCard             bool              `json:"whole_card"`
	Schedulable           bool              `json:"schedulable"`
	MixedCardNode         bool              `json:"mixed_card_node"`
	CapacityKnown         bool              `json:"capacity_known"`
	NodeSelectorsVerified bool              `json:"node_selectors_verified"`
	Total                 *int              `json:"total"`
	Available             *int              `json:"available"`
	NodeSelector          map[string]string `json:"node_selector"`
	MaxSingleNode         *int              `json:"max_single_node"`
	UpdatedAt             time.Time         `json:"updated_at"`
}

type Environment struct {
	EnvironmentID string               `json:"environment_id"`
	Name          string               `json:"name"`
	Series        string               `json:"series"`
	Description   string               `json:"description"`
	Versions      []EnvironmentVersion `json:"versions"`
	CreatedAt     time.Time            `json:"created_at"`
	UpdatedAt     time.Time            `json:"updated_at"`
}

type CreationOption struct {
	Pool                  PoolID   `json:"pool"`
	TemplateSlug          string   `json:"template_slug"`
	GPUTypeIDs            []string `json:"gpu_type_ids"`
	CoderEnvironmentValue string   `json:"coder_environment_value"`
	MaxGPUCards           int      `json:"max_gpu_cards"`
}

type EnvironmentVersion struct {
	VersionID              uuid.UUID         `json:"version_id"`
	EnvironmentID          string            `json:"environment_id"`
	VersionLabel           string            `json:"version_label"`
	Status                 string            `json:"status"`
	StatusReason           string            `json:"status_reason,omitempty"`
	ImageRef               string            `json:"image_ref"`
	PythonVersion          string            `json:"python_version"`
	CUDAVersion            string            `json:"cuda_version"`
	PyTorchVersion         string            `json:"pytorch_version"`
	IDEVersion             string            `json:"ide_version"`
	AgentVersions          map[string]string `json:"agent_versions"`
	BuildEvidence          string            `json:"build_evidence"`
	VerificationEvidence   string            `json:"verification_evidence"`
	CoderTemplateID        *uuid.UUID        `json:"coder_template_id"`
	CoderTemplateVersionID *uuid.UUID        `json:"coder_template_version_id"`
	CreationOptions        []CreationOption  `json:"creation_options"`
	PublishedAt            *time.Time        `json:"published_at"`
	CreatedAt              time.Time         `json:"created_at"`
	UpdatedAt              time.Time         `json:"updated_at"`
}

type ImageRequest struct {
	RequestID                     uuid.UUID      `json:"request_id"`
	RequesterID                   uuid.UUID      `json:"requester_id"`
	Status                        string         `json:"status"`
	Purpose                       string         `json:"purpose"`
	BaseEnvironment               string         `json:"base_environment"`
	Packages                      []ImagePackage `json:"packages"`
	GPURequired                   bool           `json:"gpu_required"`
	NVCCRequired                  bool           `json:"nvcc_required"`
	ReferenceURLs                 []string       `json:"reference_urls"`
	RelatedEnvironmentID          string         `json:"related_environment_id,omitempty"`
	AdminReason                   string         `json:"admin_reason,omitempty"`
	DeliveredEnvironmentVersionID *uuid.UUID     `json:"delivered_environment_version_id"`
	CreatedAt                     time.Time      `json:"created_at"`
	UpdatedAt                     time.Time      `json:"updated_at"`
}

type ImagePackage struct {
	Name    string `json:"name"`
	Version string `json:"version,omitempty"`
}
