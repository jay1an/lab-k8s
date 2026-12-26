package policy

import (
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func responseClient(t *testing.T, code int, body string) *Client {
	t.Helper()
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(code)
		_, _ = io.WriteString(w, body)
	}))
	t.Cleanup(server.Close)
	return New(server.URL, "test")
}

// Every consumer must be able to distinguish an empty roster from the
// absence of a snapshot, including health checks and offboarding.
func TestDesiredStateMustBeComplete(t *testing.T) {
	encode := func(change func(*DesiredState)) string {
		t.Helper()
		s := sampleState()
		change(&s)
		body, err := json.Marshal(s)
		if err != nil {
			t.Fatal(err)
		}
		return string(body)
	}
	for _, tc := range []struct {
		name   string
		status int
		body   string
	}{
		{"no body", 200, ""},
		{"null", 200, "null"},
		{"no content", 204, ""},
		{"wrong resource", 200, `{"kind":"StorageTask","task":null}`},
		{"missing users", 200, strings.Replace(encode(func(s *DesiredState) { s.Users = nil }), `"users":null`, `"other":null`, 1)},
		{"null users", 200, encode(func(s *DesiredState) { s.Users = nil })},
		{"missing timestamp", 200, strings.Replace(encode(func(*DesiredState) {}), `"generated_at":`, `"other":`, 1)},
		{"duplicate account", 200, encode(func(s *DesiredState) { s.Users = append(s.Users, s.Users[0]) })},
		{"invalid user", 200, encode(func(s *DesiredState) { s.Users[0].Namespace = "unexpected" })},
	} {
		t.Run(tc.name, func(t *testing.T) {
			c := responseClient(t, tc.status, tc.body)
			if err := c.Ready(t.Context()); err == nil {
				t.Error("invalid snapshot was reported ready")
			}
			if state, err := c.DesiredState(t.Context(), 0); err == nil || len(state.Users) > 0 {
				t.Error("invalid snapshot reached consumer")
			}
		})
	}
	valid := responseClient(t, 200, encode(func(s *DesiredState) { s.Users = []User{} }))
	if err := valid.Ready(t.Context()); err != nil {
		t.Fatalf("valid empty roster: %v", err)
	}
}

func TestResponseBoundIncludesEntireDocument(t *testing.T) {
	const limit = 8 << 20
	const document = `{"items":[]}`
	exact := document + strings.Repeat(" ", limit-len(document))
	c := responseClient(t, 200, exact)
	if _, err := c.PollTraining(t.Context()); err != nil {
		t.Fatal(err)
	}
	c = responseClient(t, 200, exact+"x")
	if _, err := c.PollTraining(t.Context()); err == nil {
		t.Fatal("oversized document accepted by discarding trailing data")
	}
}

func TestEmptyQueueRequiresAResponse(t *testing.T) {
	c := responseClient(t, 200, `{"kind":"StorageTask","task":null}`)
	if task, err := c.ClaimHomeTask(t.Context(), "worker"); err != nil || task != nil {
		t.Fatalf("explicitly empty queue: %v %v", task, err)
	}
	for _, raw := range []string{" null\n", "{}", `{"items":[]}`} {
		c = responseClient(t, 200, raw)
		if _, err := c.ClaimHomeTask(t.Context(), "worker"); err == nil {
			t.Fatal("missing task field reported as empty queue")
		}
		if _, err := c.ClaimHomeBackupTask(t.Context(), "worker"); err == nil {
			t.Fatal("missing backup field reported as empty queue")
		}
	}
	c = responseClient(t, 204, "")
	if err := c.ReportHomeTask(t.Context(), HomeTaskReport{TaskID: "test"}); err != nil {
		t.Fatalf("report with no response document: %v", err)
	}
}
