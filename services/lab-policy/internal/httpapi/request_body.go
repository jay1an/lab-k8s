package httpapi

import (
	"bytes"
	"encoding/json"
	"io"
	"net/http"
	"strings"
	"unicode/utf8"

	"lab.internal/lab-policy/internal/model"
)

const (
	purposeLimit  = 2000
	decisionLimit = 500
)

// OpenAPI maxLength counts Unicode code points. Encoded byte limits are
// separate; for example a JSON surrogate pair can take 12 bytes on the wire.
func validText(text string, limit int, required bool) bool {
	return (!required || strings.TrimSpace(text) != "") &&
		!strings.ContainsRune(text, 0) && utf8.ValidString(text) && utf8.RuneCountInString(text) <= limit
}

// Workspace requests predate the strict storage API. Ignore extra display
// fields as before, but never accept a partial object or a second document.
func readApplication(w http.ResponseWriter, r *http.Request, dst any) bool {
	body, err := io.ReadAll(http.MaxBytesReader(w, r.Body, 32<<10))
	if err != nil || !utf8.Valid(body) || !bytes.HasPrefix(bytes.TrimSpace(body), []byte("{")) || json.Unmarshal(body, dst) != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON object"))
		return false
	}
	return true
}

func validDecision(w http.ResponseWriter, r *http.Request, text string) bool {
	if !validText(text, decisionLimit, true) {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "reason must contain 1 to 500 characters"))
		return false
	}
	return true
}

// A cancellation may omit the body. Malformed input must not silently turn
// into an empty reason and withdraw the pending application.
func cancellation(r *http.Request) (string, bool) {
	data, err := io.ReadAll(io.LimitReader(r.Body, 8193))
	if err != nil || len(data) > 8192 || !utf8.Valid(data) {
		return "", false
	}
	if len(data) == 0 {
		return "", true
	}
	var fields map[string]json.RawMessage
	if json.Unmarshal(data, &fields) != nil || fields == nil {
		return "", false
	}
	raw, ok := fields["reason"]
	if !ok {
		return "", len(fields) == 0
	}
	var text *string
	if len(fields) != 1 || json.Unmarshal(raw, &text) != nil || text == nil {
		return "", false
	}
	return *text, validText(*text, decisionLimit, false)
}

// A truncated request must never turn into a request for the default disk.
func readRequestObject(w http.ResponseWriter, r *http.Request, dst any) bool {
	return readStrictObject(w, r, dst, 4096)
}

func readStrictObject(w http.ResponseWriter, r *http.Request, dst any, maxBytes int64) bool {
	raw, err := io.ReadAll(http.MaxBytesReader(w, r.Body, maxBytes))
	if err != nil || !utf8.Valid(raw) || !bytes.HasPrefix(bytes.TrimSpace(raw), []byte("{")) || decodeStrict(raw, dst) != nil {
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
