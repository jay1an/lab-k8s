package httpapi_test

import (
	"context"
	"strings"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

func TestR23HomeDiskUsageUnavailableIsNullNotZero(t *testing.T) {
	e := newEnv(t)
	owner := uuid.New()
	tok := e.login(t, coder.User{ID: owner, Username: "r23-home", Status: "active"})
	if _, err := e.st.EnsureSubject(context.Background(), owner, "r23-home", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(context.Background(), `UPDATE homes SET status='READY', hard_limit_bytes=1073741824, enforce='longhorn' WHERE coder_user_id=$1`, owner); err != nil {
		t.Fatal(err)
	}
	code, body := e.userDo(t, "GET", "/api/v2/lab/platform/me/home", tok, nil)
	if code != 200 || !strings.Contains(string(body), `"disk_usage":{"status":"unavailable"`) ||
		!strings.Contains(string(body), `"total_bytes":null`) || !strings.Contains(string(body), `"used_bytes":null`) ||
		!strings.Contains(string(body), `"available_bytes":null`) || !strings.Contains(string(body), `"source":"coder_agent"`) {
		t.Fatalf("disk usage: %d %s", code, body)
	}
	if strings.Contains(string(body), `"used_bytes":0`) || strings.Contains(string(body), `"total_bytes":0`) {
		t.Fatalf("zero-filled disk usage: %s", body)
	}
}
