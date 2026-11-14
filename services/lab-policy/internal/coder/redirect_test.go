package coder_test

import (
	"context"
	"net/http"
	"net/http/httptest"
	"testing"

	"lab.internal/lab-policy/internal/coder"
)

// The service and user tokens must never follow a redirect to another host.
func TestClientDoesNotFollowRedirectWithCredential(t *testing.T) {
	target := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		t.Error("redirect target was called")
	}))
	defer target.Close()
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		http.Redirect(w, r, target.URL, http.StatusFound)
	}))
	defer srv.Close()
	c := coder.New(srv.URL, "service-token")
	if _, err := c.ValidateSession(context.Background(), "user-token"); err == nil {
		t.Fatal("redirect should fail instead of forwarding the credential")
	}
}
