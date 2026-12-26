package store_test

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"slices"
	"strings"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

type accessCase struct {
	Name     string               `json:"name"`
	Input    store.StudentOptions `json:"input"`
	Valid    bool                 `json:"valid"`
	CanTrain bool                 `json:"can_train"`
	Reduces  []string             `json:"reduces"`
}

func accessCases(t *testing.T) []accessCase {
	t.Helper()
	b, err := os.ReadFile("../model/testdata/student_access_cases.json")
	if err != nil {
		t.Fatal(err)
	}
	var cases []accessCase
	if err := json.Unmarshal(b, &cases); err != nil {
		t.Fatal(err)
	}
	return cases
}

func TestStudentAccessCatalog(t *testing.T) {
	cases := accessCases(t)
	catalog := model.StudentCapabilities()
	valid := 0
	defaults := map[string]bool{}
	for _, c := range cases {
		current, known := model.StudentChoice(c.Input.GPUs, c.Input.Training)
		if (c.Input.Validate() == nil) != c.Valid || c.Input.HasTraining() != c.CanTrain || known != c.Valid {
			t.Fatalf("%s: policy validation and catalog disagree", c.Name)
		}
		if !known {
			continue
		}
		valid++
		if key := current.DefaultFor; key != "" {
			if defaults[key] {
				t.Fatalf("two defaults for %s", key)
			}
			defaults[key] = true
		}
		for _, p := range cases {
			if p.Valid {
				before, _ := model.StudentChoice(p.Input.GPUs, p.Input.Training)
				if current.Reduces(before) != slices.Contains(c.Reduces, p.Name) {
					t.Fatalf("unexpected reduction decision: %s to %s", p.Name, c.Name)
				}
			}
		}
	}
	if len(catalog.GPUChoices) != valid || len(defaults) != len(store.StudentProfiles()) {
		t.Fatal("missing student access scenario")
	}
	for _, profile := range store.StudentProfiles() {
		if !defaults[profile.Key] {
			t.Fatalf("missing default for %s", profile.Key)
		}
	}
	options := store.StudentOptions{}
	for i := 0; i < catalog.MaxAdvisors; i++ {
		options.Advisors = append(options.Advisors, fmt.Sprintf("%064x", i))
	}
	if options.Validate() != nil {
		t.Fatal("advisor limit rejected")
	}
	options.Advisors = append(options.Advisors, strings.Repeat("1", 64))
	if options.Validate() == nil {
		t.Fatal("advisor limit not enforced")
	}
	catalog.GPUChoices[0].GPUs = 999
	if model.StudentCapabilities().GPUChoices[0].GPUs == 999 {
		t.Fatal("catalog mutated externally")
	}
}

// Test the same projection used by job submission and Runtime. The original
// ready account is restored on rollback, including on test failure.
func checkStudentProjection(t *testing.T, st *store.PG, owner uuid.UUID) {
	t.Helper()
	ctx := context.Background()
	tx, err := st.Pool().Begin(ctx)
	if err != nil {
		t.Fatal(err)
	}
	defer tx.Rollback(ctx)
	exec := func(sql string, args ...any) {
		t.Helper()
		tag, err := tx.Exec(ctx, sql, args...)
		if err != nil || tag.RowsAffected() != 1 {
			t.Fatal(tag, err)
		}
	}
	visible := func() bool {
		t.Helper()
		var ok bool
		if err := tx.QueryRow(ctx, "SELECT EXISTS(SELECT FROM active_student_training WHERE owner_id=$1)", owner).Scan(&ok); err != nil {
			t.Fatal(err)
		}
		return ok
	}
	for _, c := range accessCases(t) {
		tier, cards := "basic", 0
		if c.Input.GPUs > 0 {
			tier, cards = "gpu", c.Input.GPUs
		}
		exec("UPDATE student_services SET settings=$2 WHERE owner_id=$1", owner, c.Input)
		exec("UPDATE subjects SET tier=$2 WHERE coder_user_id=$1", owner, tier)
		exec("UPDATE budgets SET gpu_standard=$2 WHERE coder_user_id=$1", owner, cards)
		if visible() != c.CanTrain {
			t.Fatalf("%s: PostgreSQL permission drift", c.Name)
		}
		if c.CanTrain {
			exec("UPDATE student_services SET observed=jsonb_set(observed,'{training}','false') WHERE owner_id=$1", owner)
			if visible() {
				t.Fatal("enabled before training receipt", c.Name)
			}
			exec("UPDATE student_services SET observed=jsonb_set(observed,'{training}','true') WHERE owner_id=$1", owner)
		}
	}
}
