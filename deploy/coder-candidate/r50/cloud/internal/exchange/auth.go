package exchange

import (
	"crypto/sha256"
	"crypto/subtle"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"regexp"
	"strings"
	"sync"
)

var (
	storageIDPattern = regexp.MustCompile(`^[0-9a-f]{32}$`)
	ncUIDPattern     = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`)
	hashPattern      = regexp.MustCompile(`^[0-9a-f]{64}$`)
)

var (
	ErrAuthUnavailable = errors.New("exchange authentication unavailable")
	ErrAuthDisabled    = errors.New("exchange authentication disabled")
	ErrAuthInvalid     = errors.New("exchange authentication invalid")
	ErrAuthRevoked     = errors.New("exchange credential generation revoked")
)

// AuthConfig is the only server-side credential document. It contains a hash
// of the per-generation Basic credential, never the credential itself.
type AuthConfig struct {
	Enabled        bool   `json:"enabled"`
	NCUID          string `json:"nc_uid"`
	StorageID      string `json:"storage_id"`
	Generation     int    `json:"generation"`
	Username       string `json:"username"`
	PasswordSHA256 string `json:"password_sha256"`
}

// AuthManager reloads the credential document for every authorization check.
// This makes generation revocation effective for new requests and for a body
// reader that is already streaming an upload.
type AuthManager struct {
	path     string
	identity string
	mu       sync.Mutex
}

func NewAuthManager(path string) (*AuthManager, error) {
	if strings.TrimSpace(path) == "" {
		return nil, errors.New("auth file path is required")
	}
	cfg, err := LoadAuthConfig(path)
	if err != nil {
		return nil, err
	}
	if err := cfg.Validate(); err != nil {
		return nil, err
	}
	m := &AuthManager{path: path, identity: cfg.NCUID + "\x00" + cfg.StorageID}
	return m, nil
}

func LoadAuthConfig(path string) (AuthConfig, error) {
	var cfg AuthConfig
	raw, err := os.ReadFile(path)
	if err != nil {
		return cfg, fmt.Errorf("%w: %v", ErrAuthUnavailable, err)
	}
	dec := json.NewDecoder(strings.NewReader(string(raw)))
	dec.DisallowUnknownFields()
	if err := dec.Decode(&cfg); err != nil {
		return cfg, fmt.Errorf("%w: %v", ErrAuthInvalid, err)
	}
	var trailing any
	if err := dec.Decode(&trailing); err != io.EOF {
		if err == nil {
			return cfg, fmt.Errorf("%w: trailing JSON", ErrAuthInvalid)
		}
		return cfg, fmt.Errorf("%w: trailing JSON", ErrAuthInvalid)
	}
	return cfg, nil
}

func (c AuthConfig) Validate() error {
	if c.NCUID == "" || !ncUIDPattern.MatchString(c.NCUID) {
		return fmt.Errorf("%w: invalid nc_uid", ErrAuthInvalid)
	}
	if !storageIDPattern.MatchString(c.StorageID) {
		return fmt.Errorf("%w: invalid storage_id", ErrAuthInvalid)
	}
	if c.Generation < 1 {
		return fmt.Errorf("%w: generation must be positive", ErrAuthInvalid)
	}
	if c.Username == "" || c.Username != c.NCUID {
		return fmt.Errorf("%w: username must be the bound Nextcloud UID", ErrAuthInvalid)
	}
	if !hashPattern.MatchString(c.PasswordSHA256) {
		return fmt.Errorf("%w: password_sha256 must be 64 lowercase hex characters", ErrAuthInvalid)
	}
	return nil
}

func (m *AuthManager) Path() string { return m.path }

// StartupConfig requires an explicitly enabled credential. The service refuses
// to bind a listener when the exchange is disabled.
func (m *AuthManager) StartupConfig() (AuthConfig, error) {
	cfg, err := LoadAuthConfig(m.path)
	if err != nil {
		return cfg, err
	}
	if err := cfg.Validate(); err != nil {
		return cfg, err
	}
	if cfg.NCUID+"\x00"+cfg.StorageID != m.identity {
		return cfg, fmt.Errorf("%w: immutable identity changed", ErrAuthInvalid)
	}
	if !cfg.Enabled {
		return cfg, ErrAuthDisabled
	}
	return cfg, nil
}

func (m *AuthManager) Current() (AuthConfig, error) {
	cfg, err := LoadAuthConfig(m.path)
	if err != nil {
		return cfg, err
	}
	if err := cfg.Validate(); err != nil {
		return cfg, err
	}
	if cfg.NCUID+"\x00"+cfg.StorageID != m.identity {
		return cfg, fmt.Errorf("%w: immutable identity changed", ErrAuthInvalid)
	}
	if !cfg.Enabled {
		return cfg, ErrAuthDisabled
	}
	return cfg, nil
}

// Ready reports whether the auth document is readable, valid and still bound
// to the immutable identity. Unlike Current it deliberately accepts a valid
// disabled document, so a revocation can keep the Pod routable while the
// caller observes old credentials being rejected and removes the Cloud mount.
func (m *AuthManager) Ready() error {
	cfg, err := LoadAuthConfig(m.path)
	if err != nil {
		return err
	}
	if err := cfg.Validate(); err != nil {
		return err
	}
	if cfg.NCUID+"\x00"+cfg.StorageID != m.identity {
		return fmt.Errorf("%w: immutable identity changed", ErrAuthInvalid)
	}
	return nil
}

func (m *AuthManager) Verify(username, password string) (AuthConfig, error) {
	cfg, err := m.Current()
	if err != nil {
		return cfg, err
	}
	if username != cfg.Username {
		return cfg, ErrAuthInvalid
	}
	sum := sha256.Sum256([]byte(password))
	got := hex.EncodeToString(sum[:])
	if subtle.ConstantTimeCompare([]byte(got), []byte(cfg.PasswordSHA256)) != 1 {
		return cfg, ErrAuthInvalid
	}
	return cfg, nil
}

// GenerationCurrent is the guard used by upload reads. A false result means
// the old credential generation must not be allowed to publish bytes.
func (m *AuthManager) GenerationCurrent(generation int) bool {
	cfg, err := m.Current()
	return err == nil && cfg.Generation == generation
}
