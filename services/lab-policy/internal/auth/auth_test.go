package auth_test

import (
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
)

func TestSignAndVerify(t *testing.T) {
	v := auth.NewVerifier([]byte("0123456789012345678901234567890123456789"), 5*time.Minute)
	subject := uuid.New()
	ts := time.Now().UTC().Format(time.RFC3339)
	body := []byte(`{"a":1}`)
	sig := v.Sign("POST", "/api/v2/lab/platform/requests", ts, "nonce-1", subject.String(), "", "0", body)
	id, err := v.Verify("POST", "/api/v2/lab/platform/requests", ts, "nonce-1", subject.String(), "", "0", sig, body)
	if err != nil {
		t.Fatalf("verify: %v", err)
	}
	if id.SubjectID != subject {
		t.Fatalf("subject = %v", id.SubjectID)
	}
}

func TestBodyTamperingIsRejected(t *testing.T) {
	v := auth.NewVerifier([]byte("0123456789012345678901234567890123456789"), 5*time.Minute)
	subject := uuid.New()
	ts := time.Now().UTC().Format(time.RFC3339)
	sig := v.Sign("POST", "/x", ts, "n1", subject.String(), "", "0", []byte(`{"a":1}`))
	if _, err := v.Verify("POST", "/x", ts, "n1", subject.String(), "", "0", sig, []byte(`{"a":2}`)); err == nil {
		t.Fatal("tampered body must fail")
	}
}

func TestAdminFlagIsCoveredBySignature(t *testing.T) {
	v := auth.NewVerifier([]byte("0123456789012345678901234567890123456789"), 5*time.Minute)
	subject := uuid.New()
	ts := time.Now().UTC().Format(time.RFC3339)
	sig := v.Sign("GET", "/admin", ts, "n2", subject.String(), "", "0", nil)
	if _, err := v.Verify("GET", "/admin", ts, "n2", subject.String(), "", "1", sig, nil); err == nil {
		t.Fatal("flipping the admin flag must invalidate the signature")
	}
}

func TestNonceReplayIsRejected(t *testing.T) {
	v := auth.NewVerifier([]byte("0123456789012345678901234567890123456789"), 5*time.Minute)
	subject := uuid.New()
	ts := time.Now().UTC().Format(time.RFC3339)
	sig := v.Sign("GET", "/x", ts, "same-nonce", subject.String(), "", "0", nil)
	if _, err := v.Verify("GET", "/x", ts, "same-nonce", subject.String(), "", "0", sig, nil); err != nil {
		t.Fatal(err)
	}
	if _, err := v.Verify("GET", "/x", ts, "same-nonce", subject.String(), "", "0", sig, nil); err == nil {
		t.Fatal("replayed nonce must be rejected")
	}
}

func TestStaleTimestampIsRejected(t *testing.T) {
	v := auth.NewVerifier([]byte("0123456789012345678901234567890123456789"), time.Minute)
	subject := uuid.New()
	ts := time.Now().Add(-10 * time.Minute).UTC().Format(time.RFC3339)
	sig := v.Sign("GET", "/x", ts, "n3", subject.String(), "", "0", nil)
	if _, err := v.Verify("GET", "/x", ts, "n3", subject.String(), "", "0", sig, nil); err == nil {
		t.Fatal("stale timestamp must be rejected")
	}
}
