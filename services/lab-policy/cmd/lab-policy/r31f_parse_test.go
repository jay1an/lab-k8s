package main

import (
	"testing"

	"github.com/google/uuid"
)

func TestParsePublicVolumeClaims(t *testing.T) {
	a := uuid.New()
	got, err := parsePublicVolumeClaims(`{"` + a.String() + `":["models","models","datasets"]}`)
	if err != nil || len(got[a]) != 2 || got[a][0] != "models" || got[a][1] != "datasets" {
		t.Fatalf("parse: %v %v", got, err)
	}
	if _, err := parsePublicVolumeClaims(`{"` + a.String() + `":["home"]}`); err == nil {
		t.Fatal("non-public claim accepted")
	}
	if _, err := parsePublicVolumeClaims(`{"bad":["models"]}`); err == nil {
		t.Fatal("bad owner accepted")
	}
	if got, err := parsePublicVolumeClaims(""); err != nil || len(got) != 0 {
		t.Fatalf("empty: %v %v", got, err)
	}
}
