package exchange

import (
	"net/http"
	"net/http/httptest"
	"testing"
)

func healthServer(t *testing.T, enabled bool) *Server {
	t.Helper()
	path := writeTestAuth(t, testAuthConfig(enabled, 2, "token-two"))
	manager, err := NewAuthManager(path)
	if err != nil {
		t.Fatal(err)
	}
	fs, _ := testFS(t)
	server, err := NewServer(manager, fs, "/nc-1/11111111111111111111111111111111")
	if err != nil {
		t.Fatal(err)
	}
	return server
}

func requestStatus(t *testing.T, handler http.Handler, path string) int {
	t.Helper()
	response := httptest.NewRecorder()
	handler.ServeHTTP(response, httptest.NewRequest(http.MethodGet, path, nil))
	return response.Code
}

func TestLiveAndReadySeparateFromRemovalHealth(t *testing.T) {
	active := healthServer(t, true)
	for _, path := range []string{"/healthz", "/readyz", "/livez"} {
		if got := requestStatus(t, active.Handler(), path); got != http.StatusOK {
			t.Fatalf("active %s status = %d", path, got)
		}
	}
	disabled := healthServer(t, false)
	if got := requestStatus(t, disabled.Handler(), "/healthz"); got != http.StatusServiceUnavailable {
		t.Fatalf("disabled healthz status = %d", got)
	}
	for _, path := range []string{"/readyz", "/livez"} {
		if got := requestStatus(t, disabled.Handler(), path); got != http.StatusOK {
			t.Fatalf("disabled %s status = %d", path, got)
		}
	}
}
