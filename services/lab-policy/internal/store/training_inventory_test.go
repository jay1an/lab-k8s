package store_test

import (
	"bytes"
	"context"
	"encoding/json"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/httpapi"
	"lab.internal/lab-policy/internal/model"
)

// Each read waits for the test to supply a new observation. A repeated runtime
// status or a log update should not start a new round-trip to Resources.
type trainingInventory chan chan json.RawMessage

func (q trainingInventory) Snapshot(ctx context.Context) (json.RawMessage, error) {
	reply := make(chan json.RawMessage, 1)
	select {
	case q <- reply:
	case <-ctx.Done():
		return nil, ctx.Err()
	}
	select {
	case data := <-reply:
		return data, nil
	case <-ctx.Done():
		return nil, ctx.Err()
	}
}

func TestTrainingInventoryScheduledBeforePodAttestation(t *testing.T) {
	t.Run("pending then running", func(t *testing.T) { checkPodAttestation(t, true) })
	t.Run("do not credit a different pod", func(t *testing.T) { checkPodAttestation(t, false) })
}

func checkPodAttestation(t *testing.T, samePod bool) {
	x := training(t)
	x.queue()
	x.poll("starting")
	job, pod := uuid.New(), uuid.New()
	x.report(model.TrainingReport{Phase: "train", Event: "bound", JobUID: &job})

	// The scratch ledger reset retains the device catalog. Start every
	// synthetic inventory clock at this case's time, including other types.
	x.sql("UPDATE gpu_types SET observed_at=$1", x.now)
	q := make(trainingInventory)
	ctx, cancel := context.WithCancel(x.ctx)
	defer cancel()
	token := uuid.NewString()
	s := &httpapi.Server{Store: x.st, Logger: slog.Default(), TrainingOwners: x.scope.Owners,
		PublicVolumeClaims: x.scope.Claims, Tokens: map[string]string{token: "runtime"}, Resources: q,
		Now: func() time.Time { return x.now.Add(10 * time.Second) }}
	handler := s.InternalHandler()
	s.StartGPURefresh(ctx, time.Hour)

	report := func(r model.TrainingReport, want int) {
		t.Helper()
		raw, err := json.Marshal(r)
		x.check(err)
		req := httptest.NewRequest("POST", "/internal/v1/training/jobs/"+x.id.String()+"/report", bytes.NewReader(raw))
		req.Header.Set("Authorization", "Bearer "+token)
		w := httptest.NewRecorder()
		handler.ServeHTTP(w, req)
		if w.Code != want {
			t.Fatalf("report %s: %d %s", r.Event, w.Code, w.Body.String())
		}
	}

	labels, devs := r35Good(x.now, 4)
	observedPod, available, event := pod, 3, "observed"
	if !samePod {
		observedPod, available, event = uuid.New(), 2, "running"
	}

	observe := func(seq int, running bool, want int) {
		t.Helper()
		at := x.now.Add(time.Duration(seq) * time.Second)
		var snap map[string]any
		x.check(json.Unmarshal(r35Snapshot(at, labels, devs), &snap))
		if running || !samePod {
			node := snap["nodes"].([]any)[0].(map[string]any)
			node["allocated"] = map[string]any{"gpu_cards": 1}
			node["gpu_pods"] = []any{map[string]any{"pod_uid": observedPod.String(), "namespace": model.NamespaceFor(x.owner),
				"node": "lab-t4-01", "gpu_cards": 1, "training_id": x.id.String()}}
		}
		raw, err := json.Marshal(snap)
		x.check(err)
		select {
		case reply := <-q:
			reply <- raw
		case <-time.After(2 * time.Second):
			t.Fatalf("no inventory read after transition %d", seq)
		}
		limit := time.Now().Add(2 * time.Second)
		for {
			var observed *time.Time
			x.check(x.st.Pool().QueryRow(x.ctx, "SELECT observed_at FROM gpu_types WHERE type_id=$1", model.TrainingGPU).Scan(&observed))
			if observed != nil && observed.Equal(at) {
				break
			}
			if time.Now().After(limit) {
				t.Fatal("inventory refresh not committed")
			}
			time.Sleep(5 * time.Millisecond)
		}
		if running {
			x.balance(1000, 1, want)
		} else {
			x.balance(0, 0, want)
		}
	}

	// Inventory sees a scheduled Pod but Runtime has not yet verified its UID.
	observe(1, true, 2)
	r := model.TrainingReport{Phase: "train", Event: event, JobUID: &job, PodUID: &pod}
	report(r, http.StatusOK)
	observe(2, true, available)
	r.Event = "running"
	report(r, http.StatusOK)
	r.LogTail = "epoch 1"
	report(r, http.StatusOK)
	wrong := uuid.New()
	bad := r
	bad.PodUID = &wrong
	report(bad, http.StatusConflict)
	r.Event = "completed"
	r.ExitCode = new(int)
	report(r, http.StatusOK)
	x.balance(1000, 1, available)
	select {
	case <-q:
		t.Fatal("re-read inventory for a log, rejected identity or stopping report")
	case <-time.After(40 * time.Millisecond):
	}
	r.Event = "retired"
	report(r, http.StatusOK)
	observe(3, false, available+1)
}
