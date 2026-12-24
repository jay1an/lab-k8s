package httpapi

import (
	"os"
	"path/filepath"

	"github.com/google/uuid"
)

// This projection only selects navigation for the signed-in member. It is
// optional, never grants access and is never included in other users' views.
// Nextcloud independently checks current group membership and bindings.
func academicRole(dir string, id uuid.UUID) string {
	if id == uuid.Nil {
		return ""
	}
	data, err := os.ReadFile(filepath.Join(dir, id.String()))
	if err != nil {
		return ""
	}
	switch string(data) {
	case "student", "teacher", "both":
		return string(data)
	default:
		return ""
	}
}
