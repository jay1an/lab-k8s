package httpapi_test

import (
	"context"
	"encoding/json"
	"errors"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/httpapi"
	"lab.internal/lab-policy/internal/store"
)

type r25UnavailableReader struct {
	mode string
	ws   uuid.UUID
}

func (r r25UnavailableReader) ListOwn(context.Context, uuid.UUID, int, string) (json.RawMessage, error) {
	if r.mode == "list-error" {
		return nil, errors.New("synthetic Coder unavailable")
	}
	if r.mode == "malformed-list" {
		return []byte(`{`), nil
	}
	return []byte(`{"items":[{"id":"` + r.ws.String() + `"}]}`), nil
}

func (r r25UnavailableReader) ConnectionsOwn(context.Context, uuid.UUID, uuid.UUID) (json.RawMessage, error) {
	return nil, nil
}

func (r r25UnavailableReader) AgentMetadataOwn(ctx context.Context, _ uuid.UUID, _ uuid.UUID) (json.RawMessage, error) {
	if r.mode == "metadata-timeout" {
		<-ctx.Done()
		return nil, ctx.Err()
	}
	return nil, errors.New("synthetic offline Agent")
}

func TestCoordinatorR25PersistedObservationSurvivesUpstreamFailure(t *testing.T) {
	for _, mode := range []string{"list-error", "malformed-list", "metadata-timeout", "no-reader"} {
		t.Run(mode, func(t *testing.T) {
			var reader httpapi.WorkspaceAccessReader = r25UnavailableReader{mode: mode, ws: uuid.New()}
			if mode == "no-reader" {
				reader = nil
			}
			e, _ := r5Env(t, staticResources{raw: []byte(snapshotJSON)}, reader)
			ctx := context.Background()
			owner := uuid.New()
			volume := "pvc-r25-" + uuid.NewString()
			if _, err := e.st.EnsureSubject(ctx, owner, "r25-user", ""); err != nil {
				t.Fatal(err)
			}
			if _, err := e.st.Pool().Exec(ctx, `UPDATE homes SET status='READY',
				hard_limit_bytes=1073741824, enforce='longhorn', volume_name=$2 WHERE coder_user_id=$1`, owner, volume); err != nil {
				t.Fatal(err)
			}
			observed := e.now.Add(-3 * time.Minute)
			if err := e.st.SaveHomeDiskObservation(ctx, store.HomeDiskObservation{
				OwnerID: owner, VolumeName: volume, TotalBytes: 1000, UsedBytes: 200,
				AvailableBytes: 800, ObservedAt: observed, Source: "coder_agent",
			}, e.now); err != nil {
				t.Fatal(err)
			}
			token := e.login(t, coder.User{ID: owner, Username: "r25-user", Status: "active"})
			code, body := e.userDo(t, "GET", "/api/v2/lab/platform/me/home", token, nil)
			var home struct {
				Disk httpapi.PublicDiskUsage `json:"disk_usage"`
			}
			if code != 200 || json.Unmarshal(body, &home) != nil {
				t.Fatalf("expected normal Home response, got %d: %s", code, body)
			}
			if home.Disk.Status != "stale" || home.Disk.UsedBytes == nil || *home.Disk.UsedBytes != 200 ||
				home.Disk.ObservedAt == nil || *home.Disk.ObservedAt != observed.Format(time.RFC3339) {
				t.Fatalf("persisted same-volume observation disappeared on %s: %+v", mode, home.Disk)
			}
		})
	}
}
