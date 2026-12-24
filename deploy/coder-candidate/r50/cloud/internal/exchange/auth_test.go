package exchange

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func testAuthConfig(enabled bool, generation int, token string) AuthConfig {
	sum := sha256.Sum256([]byte(token))
	return AuthConfig{
		Enabled:        enabled,
		NCUID:          "nc-1",
		StorageID:      "11111111111111111111111111111111",
		Generation:     generation,
		Username:       "nc-1",
		PasswordSHA256: hex.EncodeToString(sum[:]),
	}
}

func writeTestAuth(t *testing.T, cfg AuthConfig) string {
	t.Helper()
	path := filepath.Join(t.TempDir(), "auth.json")
	raw, err := json.Marshal(cfg)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, raw, 0600); err != nil {
		t.Fatal(err)
	}
	return path
}

func TestAuthVerifyAndGenerationRevocation(t *testing.T) {
	path := writeTestAuth(t, testAuthConfig(true, 1, "token-one"))
	manager, err := NewAuthManager(path)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := manager.StartupConfig(); err != nil {
		t.Fatal(err)
	}
	if _, err := manager.Verify("nc-1", "token-one"); err != nil {
		t.Fatal(err)
	}
	if _, err := manager.Verify("nc-1", "wrong"); !errors.Is(err, ErrAuthInvalid) {
		t.Fatalf("wrong password error = %v", err)
	}
	if !manager.GenerationCurrent(1) {
		t.Fatal("generation 1 should be current")
	}
	next := testAuthConfig(true, 2, "token-two")
	raw, _ := json.Marshal(next)
	if err := os.WriteFile(path, raw, 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := manager.Verify("nc-1", "token-one"); !errors.Is(err, ErrAuthInvalid) {
		t.Fatalf("old password did not fail after rotation: %v", err)
	}
	if _, err := manager.Verify("nc-1", "token-two"); err != nil {
		t.Fatalf("new password: %v", err)
	}
	if manager.GenerationCurrent(1) {
		t.Fatal("generation 1 should be revoked")
	}
	if !manager.GenerationCurrent(2) {
		t.Fatal("generation 2 should be current")
	}
}

func TestParsedConfigReuseRequiresIdenticalReadableBytes(t *testing.T) {
	path := writeTestAuth(t, testAuthConfig(true, 1, "first"))
	manager, err := NewAuthManager(path)
	if err != nil {
		t.Fatal(err)
	}
	info, err := os.Stat(path)
	if err != nil {
		t.Fatal(err)
	}
	if !manager.GenerationCurrent(1) || !manager.GenerationCurrent(1) {
		t.Fatal("initial configuration not active")
	}
	// Same file length and modification time are insufficient for reuse.
	rotated, _ := json.Marshal(testAuthConfig(true, 2, "second"))
	if int64(len(rotated)) != info.Size() {
		t.Fatal("fixture size changed")
	}
	if err := os.WriteFile(path, rotated, 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.Chtimes(path, info.ModTime(), info.ModTime()); err != nil {
		t.Fatal(err)
	}
	if manager.GenerationCurrent(1) || !manager.GenerationCurrent(2) {
		t.Fatal("rotation not observed")
	}
	disabled, _ := json.Marshal(testAuthConfig(false, 2, "second"))
	if err := os.WriteFile(path, disabled, 0600); err != nil {
		t.Fatal(err)
	}
	if manager.GenerationCurrent(2) || manager.Ready() != nil || manager.GenerationCurrent(2) {
		t.Fatal("disabled service must remain ready but reject uploads")
	}
	if err := os.WriteFile(path, rotated, 0600); err != nil || !manager.GenerationCurrent(2) {
		t.Fatal("could not restore test configuration")
	}
	if err := os.WriteFile(path, []byte("{"), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := manager.Current(); !errors.Is(err, ErrAuthInvalid) {
		t.Fatalf("malformed file: %v", err)
	}
	if err := os.Remove(path); err != nil {
		t.Fatal(err)
	}
	if _, err := manager.Current(); !errors.Is(err, ErrAuthUnavailable) {
		t.Fatalf("missing file: %v", err)
	}
}

func TestAuthRequiresStrictBooleansAndKnownFields(t *testing.T) {
	for name, raw := range map[string]string{
		"string enabled":    `{"enabled":"true","nc_uid":"nc-1","storage_id":"11111111111111111111111111111111","generation":1,"username":"nc-1","password_sha256":"` + strings.Repeat("a", 64) + `"}`,
		"string generation": `{"enabled":true,"nc_uid":"nc-1","storage_id":"11111111111111111111111111111111","generation":"1","username":"nc-1","password_sha256":"` + strings.Repeat("a", 64) + `"}`,
		"unknown field":     `{"enabled":true,"nc_uid":"nc-1","storage_id":"11111111111111111111111111111111","generation":1,"username":"nc-1","password_sha256":"` + strings.Repeat("a", 64) + `","extra":true}`,
		"trailing json":     `{"enabled":true,"nc_uid":"nc-1","storage_id":"11111111111111111111111111111111","generation":1,"username":"nc-1","password_sha256":"` + strings.Repeat("a", 64) + `"} {}`,
	} {
		t.Run(name, func(t *testing.T) {
			path := filepath.Join(t.TempDir(), "auth.json")
			if err := os.WriteFile(path, []byte(raw), 0600); err != nil {
				t.Fatal(err)
			}
			if _, err := NewAuthManager(path); err == nil {
				t.Fatal("invalid auth document was accepted")
			}
		})
	}
}

func TestAuthDisabledRefusesStartup(t *testing.T) {
	path := writeTestAuth(t, testAuthConfig(false, 1, "token"))
	manager, err := NewAuthManager(path)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := manager.StartupConfig(); !errors.Is(err, ErrAuthDisabled) {
		t.Fatalf("startup error = %v", err)
	}
}
