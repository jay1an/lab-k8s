package httpapi

import (
	"os"
	"path/filepath"
	"testing"

	"github.com/google/uuid"
)

func TestAcademicRoleIsPerUserAndOptional(t *testing.T) {
	dir, id := t.TempDir(), uuid.New()
	for _, role := range []string{"student", "teacher", "both", "none", "admin", "teacher\n", ""} {
		if err := os.WriteFile(filepath.Join(dir, id.String()), []byte(role), 0600); err != nil {
			t.Fatal(err)
		}
		want := ""
		if role == "student" || role == "teacher" || role == "both" {
			want = role
		}
		value, synced := academicRole(dir, id)
		if value != want || synced != (want != "" || role == "none") {
			t.Fatalf("unexpected navigation hint for %q", role)
		}
	}
	for _, missing := range []uuid.UUID{uuid.New(), uuid.Nil} {
		if value, synced := academicRole(dir, missing); value != "" || synced {
			t.Fatal("unknown account has a navigation hint")
		}
	}
}
