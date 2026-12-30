package httpapi_test

import (
	"bytes"
	"context"
	"encoding/json"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/store"
)

// Two distinct observations, independent of any viewer. Hold the reader
// after the second one so a dashboard GET cannot fetch fresh evidence.
type historyFeed struct {
	step        atomic.Int32
	first, last []byte
}

func (f *historyFeed) Snapshot(ctx context.Context) (json.RawMessage, error) {
	switch f.step.Add(1) {
	case 1:
		return f.first, nil
	case 2:
		return f.last, nil
	}
	<-ctx.Done()
	return nil, ctx.Err()
}

func checkHistoryPump(t *testing.T, e *env, admin string, owner uuid.UUID, mode string, raw []byte) {
	t.Helper()
	prior := e.now.Add(-10 * time.Second)
	second := bytes.ReplaceAll(raw, []byte(prior.Format(time.RFC3339)), []byte(prior.Add(30*time.Second).Format(time.RFC3339)))
	if _, err := e.st.Pool().Exec(t.Context(), "UPDATE gpu_types SET observed_at=$1", prior.Add(-time.Minute)); err != nil {
		t.Fatal(err)
	}
	feed := &historyFeed{first: raw, last: second}
	e.srv.Resources = feed
	e.srv.GPUVerificationOwners = map[uuid.UUID]bool{owner: true}
	e.srv.Now = func() time.Time {
		if feed.step.Load() >= 2 {
			return e.now.Add(30 * time.Second)
		}
		return e.now
	}
	ctx, cancel := context.WithTimeout(t.Context(), 4*time.Second)
	defer cancel()
	e.srv.StartGPURefresh(ctx, 10*time.Millisecond)
	for {
		var ready bool
		if err := e.st.Pool().QueryRow(ctx, "SELECT EXISTS(SELECT FROM gpu_history_hours)").Scan(&ready); err != nil {
			t.Fatal(err)
		}
		if ready {
			break
		}
		time.Sleep(5 * time.Millisecond)
	}
	for _, g := range []string{"hour", "day", "week", "month"} {
		code, body := e.userDo(t, "GET", gpuTrends+"?grain="+g, admin, nil)
		var v store.GPUHistory
		if code != 200 || json.Unmarshal(body, &v) != nil || v.Selection.Capacity != 60000 ||
			v.Selection.Measured != 30000 || v.Selection.Utilization == nil || *v.Selection.Utilization != 0 {
			t.Fatal(code, string(body))
		}
		for _, key := range []string{owner.String(), "key1", "GPU-1", "hidden-", "execution", "pod_uid", "coder-u-", "assignment_at"} {
			if strings.Contains(string(body), key) {
				t.Fatal("private evidence in response", key)
			}
		}
		if mode == "matched" {
			if len(v.Users) != 1 || !v.Users[0].Verification || v.Users[0].Username != "edit-owner" ||
				v.Users[0].Source != "training" || v.Users[0].Assigned != 60000 || v.Users[0].Measured != 30000 {
				t.Fatal(string(body))
			}
		} else if len(v.Users) != 0 {
			t.Fatal("unverified ownership", string(body))
		}
		known := mode == "matched" || mode == "wrong-user"
		if (v.Selection.Assigned == 60000) != known {
			t.Fatal("allocation evidence", string(body))
		}
	}
}
