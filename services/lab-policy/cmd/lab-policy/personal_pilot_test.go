package main

import (
	"testing"

	"github.com/google/uuid"
)

func TestPersonalImagePilotScope(t *testing.T) {
	id := uuid.New()
	if got, err := personalImagePilot(id.String(), true); err != nil || got != id {
		t.Fatal("pilot owner mismatch", err)
	}
	if got, err := personalImagePilot("", false); err != nil || got != uuid.Nil {
		t.Fatal("unconfigured scope changed", err)
	}
	for _, bad := range []string{"", uuid.Nil.String(), id.String() + ",", id.String() + "," + uuid.NewString(), "r22b", " " + id.String()} {
		if _, err := personalImagePilot(bad, true); err == nil {
			t.Errorf("accepted %q", bad)
		}
	}
}

func TestPersonalImagePilotVersion(t *testing.T) {
	id := uuid.New()
	for _, tc := range []struct {
		owner uuid.UUID
		raw   string
		valid bool
	}{
		{uuid.Nil, id.String(), false}, {uuid.New(), "", false}, {uuid.New(), uuid.Nil.String(), false},
		{uuid.New(), "pilot", false}, {uuid.New(), id.String(), true},
	} {
		got, err := pilotVersion(tc.owner, func(string) (string, bool) { return tc.raw, true })
		if (err == nil) != tc.valid || (tc.valid && got != id) {
			t.Fatal(tc, err)
		}
	}
}
