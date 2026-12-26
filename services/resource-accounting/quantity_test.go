package accounting

import (
	"strings"
	"testing"
)

func TestResourceQuantity(t *testing.T) {
	for raw, want := range map[string]int64{
		"123456789n": 124, "125000000n": 125, "501u": 1, "500m": 500,
		"500.001m": 501, "1.0000001": 1001, "1.25": 1250, "4": 4000, "0.5": 500, "2": 2000, ".5": 500,
		"0": 0, "1": 1000, "2e-3": 2, "1E+3": 1_000_000, "09": 9000,
	} {
		if got, ok := MilliCPU(raw); !ok || got != want {
			t.Errorf("MilliCPU(%q) = %d,%t want %d", raw, got, ok, want)
		}
	}
	for raw, want := range map[string]int64{
		"10Gi": 10 << 30, "1Gi": 1 << 30, "16Gi": 16 << 30, "512Mi": 512 << 20, "1000": 1000, "1.5Gi": 1536 << 20, "0.5Ki": 512, "4Mi": 4 << 20,
		"10737418240": 10 << 30, "1.024k": 1024, "1.5G": 1500000000, "20e3": 20000,
		"9007199254740991": maxExact, "1024000m": 1024, "0": 0,
	} {
		if got, ok := Bytes(raw); !ok || got != want {
			t.Errorf("Bytes(%q) = %d,%t want %d", raw, got, ok, want)
		}
	}
	if n, ok := Cards("2"); !ok || n != 2 {
		t.Fatal("two GPUs")
	}
	if n, ok := Cards("1.0"); !ok || n != 1 {
		t.Fatal("whole GPU")
	}
}

func TestQuantityIsBoundedAndNeverTruncates(t *testing.T) {
	for _, raw := range []string{"", "-0", "-1", "1/2", "0x10", "1_000", "1.2.3", "1e", "NaN", "Infinity", "1.234a", "10GiB", ".", " 1", "1e999999", "1e-999999", "1.2e1G", "9007199254740992", strings.Repeat("0", 65)} {
		for label, fn := range map[string]func(string) (int64, bool){"cpu": MilliCPU, "bytes": Bytes, "gpu": Cards} {
			if got, ok := fn(raw); ok || got != 0 {
				t.Errorf("%s accepted %q as %d", label, raw, got)
			}
		}
	}
	for _, raw := range []string{"0.1", "1.000000000000001Gi", "10737418240.000000000001", "1.01m", "8Pi"} {
		if got, ok := Bytes(raw); ok || got != 0 {
			t.Errorf("accepted inexact bytes %q as %d", raw, got)
		}
	}
	for _, raw := range []string{"0.01", "1.00000000000000001", "1Mi", "1000m", "2000u"} {
		if _, ok := Cards(raw); ok {
			t.Errorf("accepted invalid card count %q", raw)
		}
	}
}
