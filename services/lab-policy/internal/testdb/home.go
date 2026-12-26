package testdb

import (
	"strings"
	"testing"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

// ReadyHome seeds the NFS-shaped identity expected by the admission fixtures.
// Tests of provisioning itself must use the actual storage task lifecycle.
func ReadyHome(t *testing.T, st *store.PG, id uuid.UUID) {
	t.Helper()
	SetHomeQuota(t, st, id, 10<<30, "project_quota")
	written, err := st.Pool().Exec(t.Context(), `UPDATE homes
		SET uid=10001,gid=10001,project_id=100001,volume_name=$2,claim=$3,backend_kind='nfs'
		WHERE coder_user_id=$1`, id, "lab-home-"+strings.ReplaceAll(id.String(), "-", ""), model.HomeClaim(id))
	if err != nil || written.RowsAffected() != 1 {
		t.Fatalf("seed home identity: %v", err)
	}
}

// SetHomeQuota marks a test home ready without inventing a volume identity.
func SetHomeQuota(t *testing.T, st *store.PG, id uuid.UUID, limit int64, enforce string) {
	t.Helper()
	written, err := st.Pool().Exec(t.Context(), `WITH ready AS (
		UPDATE homes SET status=$2,hard_limit_bytes=$3,enforce=$4,updated_at=now()
		WHERE coder_user_id=$1 RETURNING coder_user_id)
		UPDATE ledger SET revision=revision+1,updated_at=now()
		WHERE coder_user_id IN (SELECT coder_user_id FROM ready)`, id, model.HomeReady, limit, enforce)
	if err != nil || written.RowsAffected() != 1 {
		t.Fatalf("seed home quota: %v", err)
	}
}
