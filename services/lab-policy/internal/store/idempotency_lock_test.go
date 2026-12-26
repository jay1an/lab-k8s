package store_test

import (
	"context"
	"errors"
	"sync"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/store"
)

// Each handler has to read data after taking the advisory lock. Even if
// every work slot is busy, lock owners must be able to finish the write.
func TestRequestLockKeepsOneConnectionStoreUsable(t *testing.T) {
	st := singleConnection(t, newStore(t))
	ctx, cancel := context.WithTimeout(t.Context(), time.Second)
	defer cancel()
	key := uuid.NewString()
	unlock, err := st.IdempotencyLock(ctx, key)
	if err != nil {
		t.Fatal(err)
	}
	defer unlock()
	if _, _, err := st.IdempotencyLookup(ctx, key, "POST", "/test", "hash"); !errors.Is(err, store.ErrNotFound) {
		t.Fatal("lock owner cannot read its own replay key", err)
	}
	if err := st.IdempotencyStore(ctx, key, "POST", "/test", "hash", 200, []byte("{}")); err != nil {
		t.Fatal(err)
	}
}

func TestRequestLockCancellationDoesNotStrandAUsername(t *testing.T) {
	db := newStore(t)
	first, second := singleConnection(t, db), singleConnection(t, db)
	key := store.MemberLock(uuid.NewString())
	ctx, cancel := context.WithTimeout(t.Context(), 5*time.Second)
	defer cancel()
	owner, stop := context.WithCancel(ctx)
	unlock, err := first.IdempotencyLock(owner, key)
	if err != nil {
		t.Fatal(err)
	}
	defer unlock()
	stop()
	waiting, timeout := context.WithTimeout(ctx, 100*time.Millisecond)
	defer timeout()
	if release, err := second.IdempotencyLock(waiting, key); err == nil {
		release()
		t.Fatal("a second process acquired a held registration lock")
	}
	var wg sync.WaitGroup
	for range 3 {
		wg.Go(unlock)
	}
	wg.Wait()
	for _, client := range []*store.PG{second, first} {
		free, err := client.IdempotencyLock(ctx, key)
		if err != nil {
			t.Fatal("lost a lock session after cancellation", err)
		}
		free()
	}
}
