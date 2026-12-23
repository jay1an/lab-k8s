package httpapi_test

import (
	"context"
	"io"
	"log/slog"
	"net/http/httptest"
	"testing"
	"time"

	"lab.internal/lab-policy/internal/httpapi"
)

func TestCoordinatorR15PRefreshHTTPUsesObservedTime(t *testing.T) {
	e := newEnv(t)
	clock := time.Now().UTC().Truncate(time.Second)
	srv := httptest.NewServer((&httpapi.Server{Store: e.st, Tokens: map[string]string{runtimeToken: "runtime"}, Logger: slog.New(slog.NewTextHandler(io.Discard, nil)), Now: func() time.Time { return clock }}).InternalHandler())
	t.Cleanup(srv.Close)
	e.internal = srv
	stamp := clock.Add(-2 * time.Second)
	// A freshly seeded GPU can have a newer timestamp than this delayed
	// observation. Establish the source ordering even when run in isolation.
	if _, err := e.st.Pool().Exec(t.Context(),
		`UPDATE gpu_types SET observed_at=$1 WHERE type_id='test-t4-16gb'`,
		stamp.Add(-2*time.Minute)); err != nil {
		t.Fatal(err)
	}
	send := func(at time.Time, total int) int {
		code, _ := e.serviceDo(t, "PUT", "/internal/v1/gpu-types/test-t4-16gb", runtimeToken, map[string]any{
			"total": total, "capacity_known": true, "observed_at": at.Format(time.RFC3339),
		})
		return code
	}
	first := send(stamp, 4)
	if first != 200 {
		t.Fatalf("positive refresh returned %d", first)
	}
	var stored time.Time
	if err := e.st.Pool().QueryRow(context.Background(), `SELECT observed_at FROM gpu_types WHERE type_id='test-t4-16gb'`).Scan(&stored); err != nil {
		t.Fatal(err)
	}
	second := send(stamp.Add(-time.Minute), 1)
	t.Logf("first=%d older=%d submitted=%s persisted=%s", first, second, stamp.Format(time.RFC3339), stored.Format(time.RFC3339))
	if !stored.Equal(stamp) {
		t.Errorf("HTTP refresh discarded the source timestamp")
	}
	if second != 409 {
		t.Errorf("older observation returned %d, want 409", second)
	}
}
