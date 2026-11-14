package resources_test

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"lab.internal/lab-policy/internal/resources"
)

func TestClientReadsSnapshotWithBearer(t *testing.T) {
	var gotAuth string
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/internal/v1/resources/snapshot" {
			t.Errorf("path = %s", r.URL.Path)
		}
		gotAuth = r.Header.Get("Authorization")
		_, _ = w.Write([]byte(`{"ok":true}`))
	}))
	defer srv.Close()
	c, err := resources.New(srv.URL, "read-token")
	if err != nil {
		t.Fatal(err)
	}
	raw, err := c.Snapshot(context.Background())
	if err != nil || string(raw) != `{"ok":true}` {
		t.Fatalf("snapshot = %s %v", raw, err)
	}
	if gotAuth != "Bearer read-token" {
		t.Fatalf("auth = %q", gotAuth)
	}
}

func TestClientRejectsBadConfig(t *testing.T) {
	for _, tc := range []struct{ url, token string }{
		{"ftp://x", "t"}, {"http://user:pw@host", "t"}, {"http://host", ""}, {"://bad", "t"},
	} {
		if _, err := resources.New(tc.url, tc.token); err == nil {
			t.Fatalf("accepted %+v", tc)
		}
	}
}

func TestClientDoesNotFollowRedirectWithCredential(t *testing.T) {
	target := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		t.Error("redirect target was called; credential would have leaked")
	}))
	defer target.Close()
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		http.Redirect(w, r, target.URL, http.StatusFound)
	}))
	defer srv.Close()
	c, _ := resources.New(srv.URL, "read-token")
	if _, err := c.Snapshot(context.Background()); err == nil {
		t.Fatal("redirect should fail")
	}
}

func TestClientRejectsOversizeAndErrors(t *testing.T) {
	big := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, _ = w.Write([]byte(strings.Repeat("x", (2<<20)+10)))
	}))
	defer big.Close()
	c, _ := resources.New(big.URL, "t")
	if _, err := c.Snapshot(context.Background()); err == nil {
		t.Fatal("oversize response accepted")
	}
	bad := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusInternalServerError)
	}))
	defer bad.Close()
	c2, _ := resources.New(bad.URL, "t")
	if _, err := c2.Snapshot(context.Background()); err == nil {
		t.Fatal("500 accepted")
	}
}
