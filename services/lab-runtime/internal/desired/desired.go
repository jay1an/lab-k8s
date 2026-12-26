// Package desired defines the trusted expected state that the runtime
// controller projects into Kubernetes.
//
// The business state (who exists, which tier, which budget, which grant) is
// owned by W2. W1 owns POSIX identities, backend quotas and the home claim
// binding. This package only describes the read-only snapshot the controller
// consumes; it deliberately contains no policy decisions of its own.
package desired

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"regexp"
	"sort"
	"strings"
	"time"
)

const (
	TierBasic    = "basic"
	TierGPU      = "gpu"
	TierAdvanced = "advanced"

	StatusActive    = "active"
	StatusSuspended = "suspended"
)

// State is the full snapshot.
type State struct {
	Version     int         `json:"version"`
	GeneratedAt time.Time   `json:"generated_at"`
	Provisioner Provisioner `json:"provisioner"`
	Coder       Coder       `json:"coder"`
	Users       []User      `json:"users"`

	// SSDStorageClass is chosen by the operator; empty keeps the legacy class.
	SSDStorageClass        string `json:"ssd_storage_class,omitempty"`
	WorkspacePublicGateway string `json:"workspace_public_gateway,omitempty"`
}

// Provisioner is the Coder provisioning ServiceAccount identity.
type Provisioner struct {
	Namespace      string `json:"namespace"`
	ServiceAccount string `json:"service_account"`
	ClusterRole    string `json:"cluster_role"`
}

// Coder locates the Coder control plane so workspace egress can be allowed.
type Coder struct {
	Namespace    string `json:"namespace"`
	ServicePort  int    `json:"service_port"`
	ServiceLabel string `json:"service_label"`
}

// User is one account projected into its own namespace.
//
// Revision is the policy backend's monotonic version for this projection; the
// controller never applies a snapshot older than the revision already on the
// namespace. HomeReady is reported separately from namespace readiness: a new
// account gets a safe namespace and zero compute quota before any home exists.
type User struct {
	// Only the authenticated Policy client may attach an enrollment.
	ManagedStudent bool      `json:"-"`
	ProjectViewID  string    `json:"-"`
	CloudMode      string    `json:"-"`
	UserID         string    `json:"user_id"`
	Username       string    `json:"username"`
	Status         string    `json:"status"`
	Tier           string    `json:"tier"`
	Revision       int64     `json:"revision"`
	HomeReady      bool      `json:"home_ready"`
	Quota          Quota     `json:"quota"`
	Home           Home      `json:"home"`
	Scratch        Scratch   `json:"scratch"`
	SSD            *SSD      `json:"ssd,omitempty"`
	Exchange       *Exchange `json:"exchange,omitempty"`
	// ExchangeMountState is controller-observed, never from the wire.
	ExchangeMountState string      `json:"-"`
	Workspaces         []Workspace `json:"workspaces"`
	PublicVolumeClaims []string    `json:"public_volume_claims,omitempty"`
}

// Quota is the per-user budget in the units fixed by CONTRACT.md.
type Quota struct {
	HomeGrace     bool  `json:"home_grace,omitempty"`
	Training      bool  `json:"training,omitempty"`
	CPUMillicores int64 `json:"cpu_millicores"`
	MemoryBytes   int64 `json:"memory_bytes"`
	GPUTotal      int   `json:"gpu_total"`
	GPUStandard   int   `json:"gpu_standard"`
	GPUPremium    int   `json:"gpu_premium"`
	Pods          int   `json:"pods"`
	ScratchBytes  int64 `json:"scratch_bytes"`
	// HomeStorageBytes is the storage target for the single Home PVC, from the
	// account budget. Zero means no Home claim may be created.
	HomeStorageBytes int64 `json:"home_storage_bytes"`
}

// Home is the trusted W1 binding for the persistent home volume.
type Home struct {
	Claim           string `json:"claim"`
	Volume          string `json:"volume"`
	Ready           bool   `json:"ready"`
	BackendKind     string `json:"backend_kind,omitempty"`
	StorageClass    string `json:"storage_class,omitempty"`
	CSIDriver       string `json:"csi_driver,omitempty"`
	Requested       int64  `json:"requested_bytes,omitempty"`
	Enforce         string `json:"enforce,omitempty"`
	UID             int64  `json:"uid,omitempty"`
	GID             int64  `json:"gid,omitempty"`
	Initialized     bool   `json:"initialized,omitempty"`
	BackupEnabled   bool   `json:"backup_enabled,omitempty"`
	BackupFrequency string `json:"backup_frequency,omitempty"`
}

// Exchange is the optional per-user Longhorn experiment exchange allocation.
type Exchange struct {
	StorageID           string `json:"storage_id"`
	Claim               string `json:"claim"`
	PosixUID            int64  `json:"posix_uid"`
	CapacityBytes       int64  `json:"capacity_bytes"`
	Generation          int64  `json:"generation"`
	Phase               string `json:"phase"`
	PVCUID              string `json:"pvc_uid"`
	VolumeHandle        string `json:"volume_handle"`
	FullAccountDisabled bool   `json:"full_account_disabled,omitempty"`
}

const ExchangeCapacityBytes int64 = 10 << 30

// ValidateExchangeName checks the frozen storage/claim derivation.
func ValidateExchangeName(storageID, claim string) error {
	if len(storageID) != 32 {
		return fmt.Errorf("exchange storage_id must be 32 lowercase hex characters")
	}
	for _, c := range storageID {
		if !((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f')) {
			return fmt.Errorf("exchange storage_id must be 32 lowercase hex characters")
		}
	}
	if claim != "exchange-"+storageID {
		return fmt.Errorf("exchange claim must be exchange-%s", storageID)
	}
	return nil
}

func validateExchange(ex Exchange, u User) error {
	if err := ValidateExchangeName(ex.StorageID, ex.Claim); err != nil {
		return err
	}
	if ex.PosixUID < 1000 || ex.PosixUID > 2147483646 {
		return fmt.Errorf("exchange posix_uid is out of range")
	}
	if u.Home.UID != 0 && u.Home.UID != ex.PosixUID {
		return fmt.Errorf("exchange posix_uid does not match the Home uid")
	}
	if ex.CapacityBytes != ExchangeCapacityBytes {
		return fmt.Errorf("exchange capacity_bytes must be %d", ExchangeCapacityBytes)
	}
	if ex.Generation < 1 {
		return fmt.Errorf("exchange generation must be positive")
	}
	switch ex.Phase {
	case "pending":
		if ex.PVCUID != "" || ex.VolumeHandle != "" {
			return fmt.Errorf("pending exchange must not carry pvc_uid or volume_handle")
		}
	case "ready":
		if ex.PVCUID == "" || ex.VolumeHandle == "" {
			return fmt.Errorf("ready exchange must carry pvc_uid and volume_handle")
		}
	case "revoked":
		if (ex.PVCUID == "") != (ex.VolumeHandle == "") {
			return fmt.Errorf("revoked exchange has partial volume evidence")
		}
	default:
		return fmt.Errorf("unknown exchange phase %q", ex.Phase)
	}
	return nil
}

// SSD is the trusted per-owner SSD space projected for the controller.
type SSD struct {
	SpaceID       string `json:"space_id"`
	OwnerID       string `json:"owner_id"`
	Status        string `json:"status"`
	BackendReady  bool   `json:"backend_ready"`
	BindingReady  bool   `json:"binding_ready"`
	Claim         string `json:"claim"`
	PV            string `json:"pv"`
	NFSServer     string `json:"nfs_server"`
	NFSPath       string `json:"nfs_path"`
	UID           int64  `json:"uid"`
	GID           int64  `json:"gid"`
	DesiredBytes  int64  `json:"desired_bytes"`
	CapacityBytes int64  `json:"capacity_bytes"`
	Revision      int64  `json:"revision"`
}

// Scratch describes the approved data-SSD scratch class.
type Scratch struct {
	StorageClass string `json:"storage_class"`
	MaxGiB       int    `json:"max_gib"`
}

// Workspace is a Coder workspace record known to the policy backend.
type Workspace struct {
	ID    string `json:"id"`
	State string `json:"state"`
}

var (
	uuidPattern     = regexp.MustCompile(`^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$`)
	usernamePattern = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9-]*$`)
	claimPattern    = regexp.MustCompile(`^[a-z0-9]([-a-z0-9.]*[a-z0-9])?$`)
	dnsLabel        = regexp.MustCompile(`^[a-z0-9]([-a-z0-9]*[a-z0-9])?$`)
)

const namespacePrefix = "coder-u-"

// Namespace returns the namespace owned by the given Coder user ID.
func Namespace(userID string) string { return namespacePrefix + userID }

// UserFromNamespace is the inverse of Namespace and rejects foreign namespaces.
func UserFromNamespace(namespace string) (string, bool) {
	if !strings.HasPrefix(namespace, namespacePrefix) {
		return "", false
	}
	id := strings.TrimPrefix(namespace, namespacePrefix)
	if !uuidPattern.MatchString(id) {
		return "", false
	}
	return id, true
}

// Validate checks the snapshot before anything is projected into the cluster.
func (s *State) Validate() error {
	if s.Version != 1 {
		return fmt.Errorf("unsupported desired state version %d", s.Version)
	}
	if !dnsLabel.MatchString(s.Provisioner.Namespace) {
		return fmt.Errorf("provisioner namespace %q is not a DNS label", s.Provisioner.Namespace)
	}
	if !dnsLabel.MatchString(s.Provisioner.ServiceAccount) {
		return fmt.Errorf("provisioner service account %q is not a DNS label", s.Provisioner.ServiceAccount)
	}
	if s.Coder.Namespace == "" {
		return fmt.Errorf("coder namespace is required for workspace egress policy")
	}
	if s.Coder.ServicePort <= 0 || s.Coder.ServicePort > 65535 {
		return fmt.Errorf("coder service port %d is out of range", s.Coder.ServicePort)
	}
	seenUsers := map[string]bool{}
	seenNames := map[string]bool{}
	seenClaims := map[string]bool{}
	seenExchangeStorage := map[string]bool{}
	seenExchangeClaims := map[string]bool{}
	for i, u := range s.Users {
		if err := u.Validate(); err != nil {
			return fmt.Errorf("users[%d]: %w", i, err)
		}
		if seenUsers[u.UserID] {
			return fmt.Errorf("duplicate user id %q", u.UserID)
		}
		if seenNames[strings.ToLower(u.Username)] {
			return fmt.Errorf("duplicate username %q", u.Username)
		}
		if u.Home.Claim != "" {
			if seenClaims[u.Home.Claim] {
				return fmt.Errorf("duplicate home claim %q", u.Home.Claim)
			}
			seenClaims[u.Home.Claim] = true
		}
		if u.Exchange != nil {
			if seenExchangeStorage[u.Exchange.StorageID] {
				return fmt.Errorf("duplicate exchange storage_id %s", u.Exchange.StorageID)
			}
			if seenExchangeClaims[u.Exchange.Claim] {
				return fmt.Errorf("duplicate exchange claim %s", u.Exchange.Claim)
			}
			seenExchangeStorage[u.Exchange.StorageID] = true
			seenExchangeClaims[u.Exchange.Claim] = true
		}
		seenUsers[u.UserID] = true
		seenNames[strings.ToLower(u.Username)] = true
	}
	return nil
}

// Validate checks one projected account.
func (u User) Validate() error {
	if !uuidPattern.MatchString(u.UserID) {
		return fmt.Errorf("user id %q is not a canonical Coder user UUID", u.UserID)
	}
	if !usernamePattern.MatchString(u.Username) {
		return fmt.Errorf("username %q cannot be used as a home directory", u.Username)
	}
	switch u.Status {
	case StatusActive, StatusSuspended:
	default:
		return fmt.Errorf("status %q is not active or suspended", u.Status)
	}
	switch u.Tier {
	case TierBasic, TierGPU, TierAdvanced:
	default:
		return fmt.Errorf("tier %q is not basic, gpu or advanced", u.Tier)
	}
	q := u.Quota
	if q.CPUMillicores < 0 || q.MemoryBytes < 0 || q.GPUTotal < 0 || q.GPUStandard < 0 || q.GPUPremium < 0 || q.Pods < 0 || q.ScratchBytes < 0 || q.HomeStorageBytes < 0 {
		return fmt.Errorf("quota values must not be negative")
	}
	if q.GPUTotal != q.GPUStandard+q.GPUPremium {
		return fmt.Errorf("gpu_total %d must equal gpu_standard+gpu_premium (%d+%d)", q.GPUTotal, q.GPUStandard, q.GPUPremium)
	}
	// A missing home is a normal bootstrap state, not a validation error: the
	// namespace and the zero quota exist first, the home is provisioned after.
	if u.Home.Claim != "" {
		if !claimPattern.MatchString(u.Home.Claim) || u.Home.Claim == "coder-template-preview-only" {
			return fmt.Errorf("home claim %q is not an acceptable claim name", u.Home.Claim)
		}
	}
	if u.Scratch.StorageClass != "" && !dnsLabel.MatchString(u.Scratch.StorageClass) {
		return fmt.Errorf("scratch storage class %q is not a DNS label", u.Scratch.StorageClass)
	}
	if u.Scratch.MaxGiB < 0 {
		return fmt.Errorf("scratch max_gib must not be negative")
	}
	if u.Revision < 0 {
		return fmt.Errorf("revision must not be negative")
	}
	if u.Exchange != nil {
		if err := validateExchange(*u.Exchange, u); err != nil {
			return err
		}
	}
	for _, w := range u.Workspaces {
		if !uuidPattern.MatchString(w.ID) {
			return fmt.Errorf("workspace id %q is not a canonical UUID", w.ID)
		}
	}
	return nil
}

// Hash is a stable digest of the projected fields, used to detect drift
// without writing a second copy of the business state into Kubernetes.
func (u User) Hash() string {
	projected := struct {
		UserID    string    `json:"user_id"`
		Status    string    `json:"status"`
		Tier      string    `json:"tier"`
		Revision  int64     `json:"revision"`
		HomeReady bool      `json:"home_ready"`
		Quota     Quota     `json:"quota"`
		Home      Home      `json:"home"`
		Scratch   Scratch   `json:"scratch"`
		Exchange  *Exchange `json:"exchange,omitempty"`
	}{u.UserID, u.Status, u.Tier, u.Revision, u.HomeReady, u.Quota, u.Home, u.Scratch, u.Exchange}
	raw, _ := json.Marshal(projected)
	sum := sha256.Sum256(raw)
	return hex.EncodeToString(sum[:8])
}

// Sorted returns users ordered by user ID so reconciliation is deterministic.
func (s *State) Sorted() []User {
	out := append([]User(nil), s.Users...)
	sort.Slice(out, func(i, j int) bool { return out[i].UserID < out[j].UserID })
	return out
}

// ActiveWorkspaceIDs returns the workspace UUIDs the backend currently records
// for the user. An empty list is meaningful: no workspace may be created yet.
func (u User) ActiveWorkspaceIDs() []string {
	out := make([]string, 0, len(u.Workspaces))
	for _, w := range u.Workspaces {
		out = append(out, w.ID)
	}
	return out
}

// Source loads the trusted snapshot.
type Source interface {
	Load(ctx context.Context) (*State, error)
	Name() string
}

// FileSource reads a snapshot rendered by the policy backend.
type FileSource struct {
	Path string
}

func (f FileSource) Name() string { return "file:" + f.Path }

func (f FileSource) Load(_ context.Context) (*State, error) {
	raw, err := os.ReadFile(f.Path)
	if err != nil {
		return nil, fmt.Errorf("read desired state: %w", err)
	}
	return decode(raw)
}

// HTTPSource fetches a snapshot over the internal network.
type HTTPSource struct {
	URL    string
	Token  string
	Client *http.Client
}

func (h HTTPSource) Name() string { return "http:" + h.URL }

func (h HTTPSource) Load(ctx context.Context) (*State, error) {
	client := h.Client
	if client == nil {
		client = &http.Client{Timeout: 10 * time.Second}
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, h.URL, nil)
	if err != nil {
		return nil, err
	}
	req.Header.Set("Accept", "application/json")
	if h.Token != "" {
		req.Header.Set("Authorization", "Bearer "+h.Token)
	}
	resp, err := client.Do(req)
	if err != nil {
		return nil, fmt.Errorf("fetch desired state: %w", err)
	}
	defer resp.Body.Close()
	body, err := io.ReadAll(io.LimitReader(resp.Body, 8<<20))
	if err != nil {
		return nil, fmt.Errorf("read desired state: %w", err)
	}
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("fetch desired state: %s", resp.Status)
	}
	return decode(body)
}

func decode(raw []byte) (*State, error) {
	st := &State{}
	dec := json.NewDecoder(strings.NewReader(string(raw)))
	dec.DisallowUnknownFields()
	if err := dec.Decode(st); err != nil {
		return nil, fmt.Errorf("decode desired state: %w", err)
	}
	if err := st.Validate(); err != nil {
		return nil, err
	}
	return st, nil
}
