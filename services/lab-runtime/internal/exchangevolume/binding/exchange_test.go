package binding

import (
	"strings"
	"testing"
)

func TestBindingValidatesIdentityAndEvidence(t *testing.T) {
	id := strings.Repeat("f", 32)
	ex := Exchange{StorageID: id, Claim: "exchange-" + id, PosixUID: 30110, CapacityBytes: 10 << 30, Generation: 1, Phase: "pending"}
	zero := int64(0)
	if ex.Validate(nil) != nil || ex.Validate(&ex.PosixUID) != nil || ex.Validate(&zero) == nil {
		t.Fatal("absent Home UID and mismatched Home UID must remain distinct")
	}
	for _, bad := range []string{"", id[:31], id + "f", strings.ToUpper(id), "0" + id[:30] + "g"} {
		if ValidateName(bad, "exchange-"+bad) == nil {
			t.Fatalf("malformed binding %q", bad)
		}
	}
	for _, phase := range []string{"pending", "ready", "revoked", "other"} {
		for _, uid := range []string{"", "claim"} {
			for _, handle := range []string{"", "pvc-volume"} {
				ex.Phase, ex.PVCUID, ex.VolumeHandle = phase, uid, handle
				bound := uid != "" && handle != ""
				empty := uid == "" && handle == ""
				want := phase == "pending" && empty || phase == "ready" && bound || phase == "revoked" && (bound || empty)
				if (ex.Validate(nil) == nil) != want {
					t.Fatalf("invalid decision for %s/%s/%s", phase, uid, handle)
				}
			}
		}
	}
}

func TestRevokedGenerationNeverChangesTheCreationNumber(t *testing.T) {
	for _, c := range []struct {
		created, revoked int64
		ok               bool
	}{{1, 2, true}, {3, 8, true}, {0, 1, false}, {-1, 2, false}, {2, 2, false}, {3, 2, false}} {
		if CreatedForRevocation(c.created, c.revoked) != c.ok {
			t.Fatalf("unexpected generation relation %+v", c)
		}
	}
}
