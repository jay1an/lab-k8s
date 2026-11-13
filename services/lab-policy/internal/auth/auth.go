// Package auth verifies the signed envelope that the Coder policy bridge adds
// to every request. Browsers never see the key, so they cannot mint a subject.
package auth

import (
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/google/uuid"
)

// Identity is the verified caller.
type Identity struct {
	SubjectID   uuid.UUID
	SubjectName string
	IsAdmin     bool
	Service     string
}

// Verifier checks request signatures and rejects replayed nonces.
type Verifier struct {
	secret []byte
	skew   time.Duration
	ttl    time.Duration

	mu    sync.Mutex
	seen  map[string]time.Time
	clock func() time.Time
}

// NewVerifier builds a verifier. A zero skew defaults to 5 minutes.
func NewVerifier(secret []byte, skew time.Duration) *Verifier {
	if skew <= 0 {
		skew = 5 * time.Minute
	}
	return &Verifier{secret: secret, skew: skew, ttl: 10 * time.Minute,
		seen: map[string]time.Time{}, clock: time.Now}
}

// WithClock overrides the verifier clock. Tests use it to pin time.
func (v *Verifier) WithClock(f func() time.Time) *Verifier {
	v.clock = f
	return v
}

// Canonical builds the string that is signed. Both sides must agree exactly.
func Canonical(method, path, timestamp, nonce, subject, service, admin string, body []byte) string {
	sum := sha256.Sum256(body)
	return strings.Join([]string{
		strings.ToUpper(method), path, timestamp, nonce, subject, service, admin, hex.EncodeToString(sum[:]),
	}, "\n")
}

// Sign returns the hex HMAC for the canonical request.
func (v *Verifier) Sign(method, path, timestamp, nonce, subject, service, admin string, body []byte) string {
	mac := hmac.New(sha256.New, v.secret)
	mac.Write([]byte(Canonical(method, path, timestamp, nonce, subject, service, admin, body)))
	return hex.EncodeToString(mac.Sum(nil))
}

// Verify authenticates an envelope.
func (v *Verifier) Verify(method, path, timestamp, nonce, subject, service, admin, signature string, body []byte) (*Identity, error) {
	if nonce == "" {
		return nil, errors.New("missing nonce")
	}
	ts, err := time.Parse(time.RFC3339, timestamp)
	if err != nil {
		// Accept unix seconds as a fallback for simple clients.
		secs, err2 := strconv.ParseInt(timestamp, 10, 64)
		if err2 != nil {
			return nil, fmt.Errorf("bad timestamp")
		}
		ts = time.Unix(secs, 0).UTC()
	}
	now := v.clock()
	if d := now.Sub(ts); d > v.skew || d < -v.skew {
		return nil, fmt.Errorf("timestamp outside the allowed skew")
	}
	want := v.Sign(method, path, timestamp, nonce, subject, service, admin, body)
	if !hmac.Equal([]byte(want), []byte(signature)) {
		return nil, fmt.Errorf("signature mismatch")
	}
	if !v.markNonce(nonce, now) {
		return nil, fmt.Errorf("nonce already used")
	}
	id := &Identity{Service: service, IsAdmin: admin == "1"}
	if subject != "" {
		sid, err := uuid.Parse(subject)
		if err != nil {
			return nil, fmt.Errorf("bad subject id")
		}
		id.SubjectID = sid
	}
	return id, nil
}

func (v *Verifier) markNonce(nonce string, now time.Time) bool {
	v.mu.Lock()
	defer v.mu.Unlock()
	for k, t := range v.seen {
		if now.Sub(t) > v.ttl {
			delete(v.seen, k)
		}
	}
	if _, ok := v.seen[nonce]; ok {
		return false
	}
	v.seen[nonce] = now
	return true
}
