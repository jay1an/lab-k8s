// Package auth carries the verified caller identity through the HTTP layer.
// Credential verification lives in httpapi: a Coder session for the public
// listener, a Bearer service token for the internal one.
package auth

import "github.com/google/uuid"

// Identity is the verified caller.
type Identity struct {
	SubjectID   uuid.UUID
	SubjectName string
	IsAdmin     bool
	Service     string
	// CSRF is the lab-only token for cookie-authenticated writes.
	CSRF string
}
