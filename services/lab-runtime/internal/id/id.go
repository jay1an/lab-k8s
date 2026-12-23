// Package id generates RFC 4122 version-4 UUIDs without external modules.
package id

import (
	"crypto/rand"
	"encoding/hex"
	"regexp"
)

var canonical = regexp.MustCompile(`^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$`)

// Valid accepts canonical, non-nil UUIDs for cluster and Policy identities.
func Valid(value string) bool {
	return canonical.MatchString(value) && value != "00000000-0000-0000-0000-000000000000"
}

// New returns a random version-4 UUID in canonical form.
func New() string {
	var b [16]byte
	if _, err := rand.Read(b[:]); err != nil {
		// A UUID is used for scan correlation; falling back to the zero value
		// would silently merge scans, so panicking is the safer failure.
		panic("id: no entropy source: " + err.Error())
	}
	b[6] = (b[6] & 0x0f) | 0x40
	b[8] = (b[8] & 0x3f) | 0x80
	var out [36]byte
	hex.Encode(out[0:8], b[0:4])
	out[8] = '-'
	hex.Encode(out[9:13], b[4:6])
	out[13] = '-'
	hex.Encode(out[14:18], b[6:8])
	out[18] = '-'
	hex.Encode(out[19:23], b[8:10])
	out[23] = '-'
	hex.Encode(out[24:36], b[10:16])
	return string(out[:])
}
