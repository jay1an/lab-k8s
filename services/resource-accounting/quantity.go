// Package accounting measures CPU in millicores, memory in bytes, and GPU in
// whole cards. Runtime and Resources use the same units over their JSON APIs.
package accounting

import (
	"math/big"
	"regexp"
)

// Do not round an inventory value beyond the exact integer range of a browser.
const maxExact int64 = 1<<53 - 1

// Restrict the grammar before using Rat. It also accepts hexadecimal, fractions
// such as 1/3 and huge exponents, none of which we need from an API server.
var quantity = regexp.MustCompile(`^\+?([0-9]+(?:\.[0-9]*)?|\.[0-9]+)([eE][+-]?[0-9]{1,2}|[numkMGTPE]|[KMGTPE]i)?$`)

var factors = map[string]*big.Rat{
	"n": big.NewRat(1, 1e9), "u": big.NewRat(1, 1e6), "m": big.NewRat(1, 1e3),
	"k": big.NewRat(1e3, 1), "M": big.NewRat(1e6, 1), "G": big.NewRat(1e9, 1),
	"T": big.NewRat(1e12, 1), "P": big.NewRat(1e15, 1), "E": big.NewRat(1e18, 1),
	"Ki": big.NewRat(1<<10, 1), "Mi": big.NewRat(1<<20, 1), "Gi": big.NewRat(1<<30, 1),
	"Ti": big.NewRat(1<<40, 1), "Pi": big.NewRat(1<<50, 1), "Ei": big.NewRat(1<<60, 1),
}

func base(raw string, allowUnits bool) (*big.Rat, bool) {
	if len(raw) == 0 || len(raw) > 64 {
		return nil, false
	}
	parts := quantity.FindStringSubmatch(raw)
	if parts == nil || (!allowUnits && parts[2] != "") {
		return nil, false
	}
	number, unit := parts[1], parts[2]
	factor := factors[unit]
	if factor == nil {
		number += unit
	} // no suffix or a decimal exponent
	v, ok := new(big.Rat).SetString(number)
	if !ok {
		return nil, false
	}
	if factor != nil {
		v.Mul(v, factor)
	}
	return v, true
}

func bounded(n *big.Int) (int64, bool) {
	if !n.IsInt64() || n.Sign() < 0 || n.Int64() > maxExact {
		return 0, false
	}
	return n.Int64(), true
}

// MilliCPU rounds a positive fraction of a millicore up, including values
// reported by metrics-server in nanocores. Never truncate the input string.
func MilliCPU(raw string) (int64, bool) {
	n, ok := base(raw, true)
	if !ok {
		return 0, false
	}
	n.Mul(n, factors["k"])
	var whole, remainder big.Int
	whole.QuoRem(n.Num(), n.Denom(), &remainder)
	if remainder.Sign() != 0 {
		whole.Add(&whole, big.NewInt(1))
	}
	return bounded(&whole)
}

// MatchesMilliCPU checks a fixed CPU profile without the rounding used for
// metrics. A 99.1m request is not the required 100m management slot.
func MatchesMilliCPU(raw string, want int64) bool {
	n, ok := base(raw, true)
	return ok && want >= 0 && n.Cmp(big.NewRat(want, 1000)) == 0
}

// Bytes requires a whole number of bytes, even for fractional units such as
// 1.5Gi. Rounding could otherwise make a volume look exactly the right size.
func Bytes(raw string) (int64, bool) {
	return whole(raw, true)
}

func whole(raw string, allowUnits bool) (int64, bool) {
	n, ok := base(raw, allowUnits)
	if !ok || !n.IsInt() {
		return 0, false
	}
	return bounded(n.Num())
}

// Cards only accepts a unitless whole count. Unit suffixes such as m are
// inappropriate for the laboratory's exclusive GPU allocation.
func Cards(raw string) (int64, bool) {
	return whole(raw, false)
}
