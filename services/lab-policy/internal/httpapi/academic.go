package httpapi

import (
	"os"
	"path/filepath"

	"github.com/google/uuid"
)

// These optional display hints select navigation and roster labels. An
// explicit "none" from a full sync clears an old registration role. Only
// users the sync has not seen yet need the role recorded during sign-up.
// Nextcloud independently checks current group membership and bindings.
func academicRole(dir string, id uuid.UUID) (role string, synced bool) {
	if id == uuid.Nil {
		return "", false
	}
	data, err := os.ReadFile(filepath.Join(dir, id.String()))
	if err != nil {
		return "", false
	}
	switch string(data) {
	case "student", "teacher", "both":
		return string(data), true
	case "none":
		return "", true
	default:
		return "", false
	}
}

// labelFor gives explicit directory entries (including "none") precedence.
// The roster supplies a preloaded role. A single-user request loads it lazily.
func (s *Server) labelFor(owner uuid.UUID, registered func() string) string {
	if result, synced := academicRole("/etc/lab-academic", owner); synced {
		return result
	}
	if s.Members != nil {
		return registered()
	}
	return ""
}
