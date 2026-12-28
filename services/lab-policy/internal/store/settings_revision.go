package store

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
)

// SettingsRevision is an optimistic concurrency check, never a credential.
// Admission, usage samples and agent restarts change the ledger revision but
// do not invalidate a form. Switching the member or the GPU authority does.
func (d AccountDetails) SettingsRevision() (string, error) {
	return settingsRevision(d.Subject, d.Account.Limits, d.ManagedGPU)
}

func settingsRevision(subject model.Subject, limits model.Budget, managed bool) (string, error) {
	// This projection contains only IDs, strings, booleans and nullable integers.
	fields := struct {
		ID             uuid.UUID
		Username       string
		Tier           model.Tier
		Status         model.AccountStatus
		Admin, Managed bool
		Limits         model.Budget
	}{subject.CoderUserID, subject.Username, subject.Tier, subject.Status, subject.IsAdmin, managed, limits}
	data, err := json.Marshal(fields)
	if err != nil {
		return "", err
	}
	digest := sha256.Sum256(data)
	return hex.EncodeToString(digest[:]), nil
}
