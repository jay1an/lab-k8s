package httpapi_test

import (
	"bytes"
	"encoding/json"
	"io"
	"net/http"
	"strings"
	"sync"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

// A retry after an ambiguous network result must not create a second ticket.
func TestCoordinatorR15ImageRequestRetryIsIdempotent(t *testing.T) {
	e := newEnv(t)
	token := e.login(t, coder.User{ID: uuid.New(), Username: "review-member", Status: "active"})
	body := []byte(`{"purpose":"same requirement","base_environment":"cpu-dev","packages":[{"name":"git"}]}`)
	var ids []uuid.UUID
	for i := 0; i < 2; i++ {
		req, err := http.NewRequest(http.MethodPost, e.public.URL+"/api/v2/lab/platform/image-requests", bytes.NewReader(body))
		if err != nil {
			t.Fatal(err)
		}
		req.Header.Set("Coder-Session-Token", token)
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set("Idempotency-Key", "coordinator-r15-same-request")
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		data, err := io.ReadAll(resp.Body)
		resp.Body.Close()
		if err != nil {
			t.Fatal(err)
		}
		if resp.StatusCode != 201 && resp.StatusCode != 200 {
			t.Fatalf("retry HTTP %d: %s", resp.StatusCode, data)
		}
		var ticket struct {
			ID uuid.UUID `json:"request_id"`
		}
		if err := json.Unmarshal(data, &ticket); err != nil {
			t.Fatal(err)
		}
		ids = append(ids, ticket.ID)
	}
	if ids[0] == uuid.Nil || ids[0] != ids[1] {
		t.Fatalf("same identity/key/body created two tickets: %v", ids)
	}
}

// A browser retry can overlap the first request while its response is delayed.
// The same idempotency key must serialize the effect, not only cache it later.
func TestCoordinatorR15ConcurrentImageRequestRetry(t *testing.T) {
	e := newEnv(t)
	// Model an ordinary slow insert so the retry overlaps the first effect.
	// This fixture exists only in the review test's isolated database/schema.
	_, err := e.st.Pool().Exec(t.Context(), `CREATE FUNCTION r15_review_delay() RETURNS trigger LANGUAGE plpgsql AS $$
		BEGIN PERFORM pg_sleep(0.1); RETURN NEW; END $$;
		CREATE TRIGGER r15_review_delay BEFORE INSERT ON image_requests FOR EACH ROW EXECUTE FUNCTION r15_review_delay()`)
	if err != nil {
		t.Fatal(err)
	}
	defer e.st.Pool().Exec(t.Context(), `DROP TRIGGER r15_review_delay ON image_requests; DROP FUNCTION r15_review_delay()`)
	token := e.login(t, coder.User{ID: uuid.New(), Username: "concurrent-review", Status: "active"})
	if code, body := e.userDo(t, "GET", "/api/v2/lab/platform/me", token, nil); code != 200 {
		t.Fatalf("identity setup: %d %s", code, body)
	}
	start := make(chan struct{})
	type result struct {
		id     uuid.UUID
		status int
		err    error
	}
	results := make(chan result, 8)
	var wg sync.WaitGroup
	for i := 0; i < 8; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			<-start
			req, err := http.NewRequest(http.MethodPost, e.public.URL+"/api/v2/lab/platform/image-requests", strings.NewReader(`{"purpose":"overlapping retry","base_environment":"cpu-dev"}`))
			if err != nil {
				results <- result{err: err}
				return
			}
			req.Header.Set("Content-Type", "application/json")
			req.Header.Set("Coder-Session-Token", token)
			req.Header.Set("Idempotency-Key", "coordinator-r15-concurrent")
			resp, err := http.DefaultClient.Do(req)
			if err != nil {
				results <- result{err: err}
				return
			}
			var ticket struct {
				ID uuid.UUID `json:"request_id"`
			}
			err = json.NewDecoder(resp.Body).Decode(&ticket)
			resp.Body.Close()
			results <- result{id: ticket.ID, status: resp.StatusCode, err: err}
		}()
	}
	close(start)
	wg.Wait()
	close(results)
	ids := map[uuid.UUID]bool{}
	for r := range results {
		if r.err != nil || (r.status != 200 && r.status != 201) || r.id == uuid.Nil {
			t.Fatalf("retry response: status=%d id=%s err=%v", r.status, r.id, r.err)
		}
		ids[r.id] = true
	}
	if len(ids) != 1 {
		t.Fatalf("one identity/key/body concurrently created %d distinct tickets", len(ids))
	}
}

// An administrator's reference must identify a real matching Coder version,
// rather than publishing unrelated or nonexistent UUIDs into the user catalog.
func TestCoordinatorR15PublishRejectsUnverifiedTemplateReference(t *testing.T) {
	e := newEnv(t)
	admin := uuid.New()
	token := e.login(t, coder.User{ID: admin, Username: "review-admin", Status: "active"})
	e.userDo(t, "GET", "/api/v2/lab/platform/me", token, nil)
	if err := e.st.BootstrapAdmin(t.Context(), admin, "review-admin"); err != nil {
		t.Fatal(err)
	}
	base := "/api/v2/lab/platform/admin/environments/review-cpu"
	if code, body := e.userDo(t, "POST", "/api/v2/lab/platform/admin/environments", token,
		map[string]any{"environment_id": "review-cpu", "name": "Review", "series": "cpu-dev"}); code != 201 {
		t.Fatalf("create environment: %d %s", code, body)
	}
	code, data := e.userDo(t, "POST", base+"/versions", token, map[string]any{
		"version_label": "v1", "image_ref": "example.invalid/cpu@sha256:" + strings.Repeat("a", 64),
		"build_evidence": "unverified-text", "verification_evidence": "unverified-text",
		"coder_template_id": uuid.New(), "coder_template_version_id": uuid.New(),
	})
	if code != 201 {
		t.Fatalf("create draft: %d %s", code, data)
	}
	var draft struct {
		ID uuid.UUID `json:"version_id"`
	}
	if err := json.Unmarshal(data, &draft); err != nil {
		t.Fatal(err)
	}
	code, data = e.userDo(t, "POST", base+"/versions/"+draft.ID.String()+"/publish", token, nil)
	if code == 200 {
		t.Fatalf("nonexistent/unverified Coder template and version published: HTTP %d", code)
	}
}
