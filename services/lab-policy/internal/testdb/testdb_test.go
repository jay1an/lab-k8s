package testdb_test

import (
	"testing"

	"lab.internal/lab-policy/internal/testdb"
)

// Killing a test-specific observation row must not change the next
// inventory's initial state, even while both stores are open.
func TestFixturesStartFromIndependentMigrations(t *testing.T) {
	outer := testdb.Open(t)
	var expected int
	if err := outer.Pool().QueryRow(t.Context(), "SELECT count(*) FROM gpu_types").Scan(&expected); err != nil || expected == 0 {
		t.Fatal("missing seed", err)
	}
	if _, err := outer.Pool().Exec(t.Context(), "DELETE FROM gpu_types"); err != nil {
		t.Fatal(err)
	}
	var schema string
	t.Run("same process", func(t *testing.T) {
		inner := testdb.Open(t)
		var count int
		if err := inner.Pool().QueryRow(t.Context(), "SELECT current_schema(),count(*) FROM gpu_types").Scan(&schema, &count); err != nil || count != expected {
			t.Fatal("inherited another fixture", count, err)
		}
	})
	var gone bool
	var count int
	err := outer.Pool().QueryRow(t.Context(), "SELECT to_regnamespace($1::text) IS NULL, count(*) FROM gpu_types", schema).Scan(&gone, &count)
	if err != nil || !gone || count != 0 {
		t.Fatal("unexpected fixture after cleanup", gone, count, err)
	}
}
