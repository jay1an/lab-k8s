package httpapi

import (
	"io"
	"net/http"
	"strings"

	"lab.internal/lab-policy/internal/model"
)

// A truncated request must never turn into a request for the default disk.
func readRequestObject(w http.ResponseWriter, r *http.Request, dst any) bool {
	raw, err := io.ReadAll(http.MaxBytesReader(w, r.Body, 4096))
	if err != nil || !strings.HasPrefix(strings.TrimSpace(string(raw)), "{") || decodeStrict(raw, dst) != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid request body"))
		return false
	}
	return true
}

// Backup and SSD sync settings use full replacements. An absent switch is
// never an instruction to turn off an existing schedule.
func readSchedule(w http.ResponseWriter, r *http.Request) (bool, string, bool) {
	var body struct {
		Enabled   *bool  `json:"enabled"`
		Frequency string `json:"frequency"`
	}
	if !readRequestObject(w, r, &body) {
		return false, "", false
	}
	if body.Enabled == nil || body.Frequency == "" {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "enabled and frequency are required"))
		return false, "", false
	}
	return *body.Enabled, body.Frequency, true
}
