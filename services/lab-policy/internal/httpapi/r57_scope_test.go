package httpapi_test

import (
	"context"
	"net/http"
	"strings"
	"testing"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
)

func TestR57PilotScope(t *testing.T) {
	e, _, _, _, _, _ := imageEnv(t)
	owner, other, admin := uuid.New(), uuid.New(), uuid.New()
	e.srv.PersonalImagesEnabled = true
	e.srv.PersonalImagePilotOwner = owner
	e.srv.PersonalImagesW3URL = "http://127.0.0.1:1"
	if err := e.st.BootstrapAdmin(context.Background(), admin, "qa-admin"); err != nil {
		t.Fatal(err)
	}
	first := e.login(t, coder.User{ID: owner, Username: "qa-owner", Status: "active"})
	second := e.login(t, coder.User{ID: other, Username: "qa-other", Status: "active"})
	review := e.login(t, coder.User{ID: admin, Username: "qa-admin", Status: "active"})
	const base = "/api/v2/lab/platform/personal-images"
	for _, tc := range []struct{ token, enabled, review string }{{first, "true", "false"}, {second, "false", "false"}, {review, "false", "true"}} {
		code, raw := e.userDo(t, http.MethodGet, base+"/capabilities", tc.token, nil)
		if code != 200 || !strings.Contains(string(raw), `"enabled":`+tc.enabled) || !strings.Contains(string(raw), `"review_enabled":`+tc.review) || !strings.Contains(string(raw), `"private_only":true`) {
			t.Fatal(code, string(raw))
		}
	}
	for _, endpoint := range []struct{ method, path string }{{"POST", ""}, {"GET", ""}, {"GET", "/" + uuid.NewString()}, {"POST", "/" + uuid.NewString() + "/complete"}, {"POST", "/" + uuid.NewString() + "/retry"}, {"POST", "/" + uuid.NewString() + "/revoke"}, {"PUT", "/" + uuid.NewString() + "/chunks"}} {
		code, raw := e.userDo(t, endpoint.method, base+endpoint.path, second, nil)
		if code != http.StatusForbidden {
			t.Errorf("%s %s: %d %s", endpoint.method, endpoint.path, code, raw)
		}
	}
	code, _ := e.userDo(t, "GET", base, first, nil)
	if code != 200 {
		t.Fatalf("owner list %d", code)
	}
	code, _ = e.userDo(t, "GET", "/api/v2/lab/platform/admin/personal-images", review, nil)
	if code != 200 {
		t.Fatalf("admin review %d", code)
	}
	for _, params := range []map[string]any{
		{"pool": "gpu-standard", "name": "QA", "source": "upload", "size_bytes": 16},
		{"pool": "cpu", "name": "QA", "source": "registry", "reference": "lab.local/test:v1"},
	} {
		code, _ = e.userDo(t, "POST", base, first, params)
		if code != 400 {
			t.Fatalf("unsupported pilot import %d", code)
		}
	}
	code, _ = e.userDo(t, "POST", base, first, map[string]any{"pool": "cpu", "name": "QA", "source": "upload", "size_bytes": 16, "allow_public": true})
	if code != 400 {
		t.Fatalf("pilot public consent %d", code)
	}
}
