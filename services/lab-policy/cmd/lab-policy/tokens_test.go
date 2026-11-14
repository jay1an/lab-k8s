package main

import "testing"

func TestParseTokensSeparateRoles(t *testing.T) {
	got, err := parseTokens("", "r0123456789abcdef01234567", "s0123456789abcdef01234567", "p0123456789abcdef01234567")
	if err != nil {
		t.Fatal(err)
	}
	for token, role := range map[string]string{
		"r0123456789abcdef01234567": "runtime",
		"s0123456789abcdef01234567": "storage",
		"p0123456789abcdef01234567": "provisioner",
	} {
		if got[token] != role {
			t.Fatalf("token mapped to %q, want %q", got[token], role)
		}
	}
}

func TestParseTokensCombinedStillWorks(t *testing.T) {
	got, err := parseTokens("runtime:a0123456789abcdef01234567,storage:b0123456789abcdef01234567", "", "", "")
	if err != nil || len(got) != 2 {
		t.Fatalf("combined form failed: %v %v", got, err)
	}
}

func TestParseTokensRejectsSharedTokenAcrossRoles(t *testing.T) {
	tok := "x0123456789abcdef01234567"
	if _, err := parseTokens("runtime:"+tok+",storage:"+tok, "", "", ""); err == nil {
		t.Fatal("shared token accepted")
	}
}

func TestParseTokensRejectsDuplicateRoleConflict(t *testing.T) {
	if _, err := parseTokens("runtime:a0123456789abcdef01234567", "b0123456789abcdef01234567", "", ""); err == nil {
		t.Fatal("two different runtime tokens accepted")
	}
}
