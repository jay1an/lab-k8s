package httpapi

import (
	"os"
	"path/filepath"
	"testing"

	"github.com/google/uuid"
)

func TestAcademicRoleIsPerUserAndOptional(t *testing.T) {
	dir, id := t.TempDir(), uuid.New()
	for _, role := range []string{"student", "teacher", "both", "admin", "teacher\n", ""} {
		if err := os.WriteFile(filepath.Join(dir, id.String()), []byte(role), 0600); err != nil {
			t.Fatal(err)
		}
		want := ""
		if role == "student" || role == "teacher" || role == "both" {
			want = role
		}
		if academicRole(dir, id) != want || academicRole(dir, uuid.New()) != "" || academicRole(dir, uuid.Nil) != "" {
			t.Fatalf("unexpected navigation hint for %q", role)
		}
	}
}
