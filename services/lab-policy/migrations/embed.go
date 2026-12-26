// Package migrations embeds the SQL schema so the service can migrate itself.
package migrations

import "embed"

// FS holds the ordered migration files.
//
//go:embed *.sql
var FS embed.FS
