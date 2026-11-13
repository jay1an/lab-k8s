// Package migrations embeds the SQL schema so the service can migrate itself.
package migrations

import "embed"

// FS holds the ordered, additive migration files.
//
//go:embed *.sql
var FS embed.FS
