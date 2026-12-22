package main

import "testing"

func TestR57ParseTokensPersonalImageW1Role(t *testing.T) {
	tok := "q0123456789abcdef01234567"
	got, err := parseTokens("personal-image-w1:"+tok, "", "", "")
	if err != nil {
		t.Fatal(err)
	}
	if got[tok] != "personal-image-w1" {
		t.Fatalf("role = %q", got[tok])
	}
	if _, err := parseTokens("personal-image-w1:"+tok, "", "", ""); err != nil {
		t.Fatalf("duplicate same role: %v", err)
	}
	// The same token cannot be reused as a provisioner token.
	if _, err := parseTokens("personal-image-w1:"+tok, "", "", tok); err == nil {
		t.Fatal("shared personal-image/provisioner token accepted")
	}
}
