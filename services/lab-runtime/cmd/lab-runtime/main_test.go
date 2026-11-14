package main

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestDeployedModeIncludesAdmissionEndpoint(t *testing.T) {
	for _, mode := range []string{"all", "admission", "controller"} {
		t.Run(mode, func(t *testing.T) {
			mux := http.NewServeMux()
			if err := registerServices(mux, config{mode: mode}, nil, "", nil); err != nil {
				t.Fatal(err)
			}
			response := httptest.NewRecorder()
			mux.ServeHTTP(response, httptest.NewRequest("POST", "/validate", strings.NewReader(`{}`)))
			want := http.StatusBadRequest
			if mode == "controller" {
				want = http.StatusNotFound
			}
			if response.Code != want {
				t.Fatalf("mode=%s /validate=%d, want %d", mode, response.Code, want)
			}
		})
	}
}
