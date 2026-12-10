package main

import (
	"testing"

	"github.com/google/uuid"
)

func TestR41OPilotOwnerValidation(t *testing.T) {
	valid := uuid.MustParse("00000000-0000-0000-0000-000000000101")
	for _, raw := range []string{"", "   ", ",", " , ", "not-a-uuid", valid.String() + "," + uuid.NewString()} {
		owners, err := parsePilotOwners(raw)
		if err == nil && len(owners) == 1 && owners[0] == valid {
			continue
		}
		if err := validatePilotScope(true, owners); err == nil {
			t.Fatalf("accepted invalid pilot scope %q: %+v", raw, owners)
		}
	}
	owners, err := parsePilotOwners(valid.String())
	if err != nil || len(owners) != 1 {
		t.Fatalf("valid owner: %+v %v", owners, err)
	}
	if err := validatePilotScope(true, owners); err != nil {
		t.Fatal(err)
	}
	if err := validatePilotScope(false, nil); err != nil {
		t.Fatal(err)
	}
}
