package store_test

import (
	"errors"
	"fmt"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func requireVolumeConflict(t *testing.T, err error) {
	t.Helper()
	var m *model.Error
	if !errors.As(err, &m) || m.Code != model.CodeConflict || m.Details["reason"] != "volume_binding_conflict" {
		t.Fatalf("expected disk ownership conflict, got %v", err)
	}
}

func pendingExchange(t *testing.T, st *store.PG, number int) store.ExchangeObservation {
	t.Helper()
	return pendingExchangeFor(t, st, exchangeUser(t, st, number), number)
}

func pendingExchangeFor(t *testing.T, st *store.PG, owner uuid.UUID, number int) store.ExchangeObservation {
	t.Helper()
	label := fmt.Sprintf("test-%d", number)
	id := strings.ReplaceAll(uuid.NewString(), "-", "")
	input := exchangeInput(owner, id, label, "https://idp.example.invalid/realms/lab", label, number, true, true)
	rec, err := st.ImportExchangeBinding(t.Context(), input, uuid.New(), time.Now())
	if err != nil {
		t.Fatal(err)
	}
	pvc := uuid.NewString()
	return store.ExchangeObservation{
		StorageID: id, CoderUUID: owner.String(), Namespace: rec.Namespace, Claim: rec.Claim,
		PosixUID: number, CapacityBytes: store.ExchangeCapacityBytes, Generation: rec.Generation,
		PVCUID: pvc, VolumeHandle: "pvc-" + pvc,
	}
}

func TestExchangeFirstObservationMustBeUsable(t *testing.T) {
	for _, kind := range []string{"wrong-handle", "zero", "arbitrary-text"} {
		t.Run(kind, func(t *testing.T) {
			st := newStore(t)
			original := pendingExchange(t, st, 31081)
			bad := original
			switch kind {
			case "wrong-handle":
				bad.VolumeHandle = "pvc-" + uuid.NewString()
			case "zero":
				bad.PVCUID = uuid.Nil.String()
				bad.VolumeHandle = "pvc-" + bad.PVCUID
			case "arbitrary-text":
				bad.PVCUID = "pending"
				bad.VolumeHandle = "pvc-" + bad.PVCUID
			}
			rec, err := st.RecordExchangeObservation(t.Context(), bad, time.Now())
			if err == nil {
				t.Fatalf("inconsistent confirmation became %s, usable=%v", rec.Phase, rec.ReadyForUse())
			}
			if valid, err := st.RecordExchangeObservation(t.Context(), original, time.Now()); err != nil || !valid.ReadyForUse() {
				t.Fatalf("valid retry failed: %v", err)
			}
		})
	}
}

func TestExchangeRestoreRetainsOriginalDisk(t *testing.T) {
	ctx := t.Context()
	for _, legacy := range []bool{true, false} {
		t.Run(fmt.Sprintf("legacy=%v", legacy), func(t *testing.T) {
			st := newStore(t)
			obs := pendingExchange(t, st, 31082)
			if _, err := st.RecordExchangeObservation(ctx, obs, time.Now()); err != nil {
				t.Fatal(err)
			}
			if legacy {
				// A pre-R79 binding has its original volume only in exchange_bindings.
				if _, err := st.Pool().Exec(ctx, `DELETE FROM student_exchange_volumes WHERE storage_id=$1`, obs.StorageID); err != nil {
					t.Fatal(err)
				}
			}
			for cycle := range 2 {
				if _, err := st.RevokeExchange(ctx, obs.StorageID, uuid.New(), time.Now()); err != nil {
					t.Fatal(err)
				}
				restored, err := st.RestoreExchange(ctx, obs.StorageID, uuid.New(), time.Now())
				if err != nil || restored.Phase != "pending" || restored.PVCUID != "" || restored.VolumeHandle != "" {
					t.Fatalf("restore %d: %v", cycle, err)
				}
				obs.Generation = restored.Generation
				replacement := obs
				replacement.PVCUID = uuid.NewString()
				replacement.VolumeHandle = "pvc-" + replacement.PVCUID
				if _, err := st.RecordExchangeObservation(ctx, replacement, time.Now()); err == nil {
					t.Fatal("restore accepted a different disk")
				}
				valid, err := st.RecordExchangeObservation(ctx, obs, time.Now())
				if err != nil || !valid.ReadyForUse() {
					t.Fatalf("original disk could not be recovered: %v", err)
				}
			}
		})
	}
}

func TestExchangeConcurrentConfirmationsCannotShareOneDisk(t *testing.T) {
	st := newStore(t)
	ctx := t.Context()
	first, second := pendingExchange(t, st, 31083), pendingExchange(t, st, 31084)
	second.PVCUID, second.VolumeHandle = first.PVCUID, first.VolumeHandle
	start := make(chan struct{})
	var wg sync.WaitGroup
	errs := make([]error, 2)
	for i, obs := range []store.ExchangeObservation{first, second} {
		wg.Go(func() {
			<-start
			_, errs[i] = st.RecordExchangeObservation(ctx, obs, time.Now())
		})
	}
	close(start)
	wg.Wait()
	if (errs[0] == nil) == (errs[1] == nil) {
		t.Fatalf("wanted one owner and one conflict, got %v", errs)
	}
	requireVolumeConflict(t, errors.Join(errs...))
	var active int
	if err := st.Pool().QueryRow(ctx, "SELECT count(*) FROM exchange_bindings WHERE phase='ready'").Scan(&active); err != nil || active != 1 {
		t.Fatalf("ready owners=%d err=%v", active, err)
	}
}
