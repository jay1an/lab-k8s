package httpapi_test

import (
	"bytes"
	"encoding/json"
	"io"
	"net/http"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

const (
	gpuReport = "/api/v2/lab/platform/admin/gpu-credits"
	gpuLive   = "/api/v2/lab/platform/admin/gpu-activity"
	gpuTrends = "/api/v2/lab/platform/admin/gpu-history"
)

func TestAdminGPUReadBoundaries(t *testing.T) {
	e := newEnv(t)
	_, admin, owner := openSettings(t, e)
	e.srv.GPUVerificationOwners = map[uuid.UUID]bool{owner: true}
	student := e.login(t, coder.User{ID: owner, Username: "edit-owner", Status: "active"})
	for _, path := range []string{gpuReport, gpuLive, gpuTrends} {
		for token, status := range map[string]int{"": 401, student: 403} {
			if code, raw := e.userDo(t, "GET", path, token, nil); code != status || bytes.Contains(raw, []byte("edit-owner")) {
				t.Fatal(path, code, string(raw))
			}
		}
		req, _ := http.NewRequest("GET", e.public.URL+path, nil)
		req.Header.Set("Coder-Session-Token", admin)
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		body, err := io.ReadAll(resp.Body)
		resp.Body.Close()
		if err != nil || resp.StatusCode != 200 || resp.Header.Get("Cache-Control") != "private, no-store" {
			t.Fatal(path, resp.StatusCode, string(body))
		}
		if path == gpuReport {
			var report store.CreditOverview
			if err = json.Unmarshal(body, &report); err != nil || !report.Simulated || len(report.Items) != 2 || report.Pending == nil ||
				!report.Items[1].Verification || report.Items[1].Owner != owner || report.Items[0].Verification {
				t.Fatal("incomplete report", string(body), err)
			}
		} else if path == gpuTrends {
			var v store.GPUHistory
			if json.Unmarshal(body, &v) != nil || len(v.Buckets) != 14 || v.Users == nil || v.Selection.Utilization != nil || v.Since != nil {
				t.Fatal("no historical measurements", string(body))
			}
			for _, q := range []string{"?grain=", "?grain=year", "?grain=day&grain=month", "?date=3000-10-12", "?date=2026-02-30", "?date=2000-01-01", "?date=bad;query", "?focus=1", "?focus=2030-01-01T00:00:00Z"} {
				if code, _ := e.userDo(t, "GET", path+q, admin, nil); code != 400 {
					t.Fatal(q, code)
				}
			}
		} else if !bytes.Contains(body, []byte(`"cluster":null`)) || !bytes.Contains(body, []byte(`"queue":[]`)) {
			t.Fatal("no telemetry must not read as an idle cluster", string(body))
		}
		for _, query := range []string{"?owner=any", "?period=2026-09&period=2026-08", "?period=2026-13", "?period=3000-01", "?period=", "?period=bad;args"} {
			if code, _ := e.userDo(t, "GET", path+query, admin, nil); code != 400 {
				t.Fatal(path+query, code)
			}
		}
	}
	if _, err := e.st.Pool().Exec(t.Context(), "DELETE FROM platform_admins"); err != nil {
		t.Fatal(err)
	}
	for _, path := range []string{gpuLive, gpuReport, gpuTrends} {
		if code, _ := e.userDo(t, "GET", path, admin, nil); code != 403 {
			t.Fatal("revoked admin", path, code)
		}
	}
}

func TestAdminGPUActivityVerifiedAttribution(t *testing.T) {
	for _, mode := range []string{"matched", "wrong-user", "old-observation", "duplicate", "inconsistent", "expired", "inventory", "wrong-pod", "wrong-node", "incomplete", "old-assignment"} {
		t.Run(mode, func(t *testing.T) {
			e := newEnv(t)
			_, admin, owner := openSettings(t, e)
			task, pod := uuid.New(), uuid.New()
			other := uuid.New()
			if _, err := e.st.EnsureSubject(t.Context(), other, "next-queued", "候选人"); err != nil {
				t.Fatal(err)
			}
			_, err := e.st.Pool().Exec(t.Context(), `INSERT INTO training_jobs
                (id,owner_id,request_key,spec,status,reason,phase,posix_uid,volume_name,contract,job_uid,pod_uid,deadline,created_at,updated_at,ready_at,started_at,placement)
                VALUES($1,$2,gen_random_uuid(),'{"gpu_count":2,"script":"hidden-file.py"}','running','','train',1050,'volume-private',
                    repeat('a',64),gen_random_uuid(),$3,$4::timestamptz+interval '1 hour',$4,$4,$4,$4,
                    '{"gpu_type_id":"tesla-t4-16gb","gpu_tier":"standard","node":"lab-t4-01"}'),
                    (gen_random_uuid(),$5,gen_random_uuid(),'{"gpu_count":2}','queued','waiting_for_node','','1060','pending-private',
                    '',null,null,null,$4,$4,$4,null,null)`, task, owner, pod, e.now, other)
			if err != nil {
				t.Fatal(err)
			}
			raw := mutateSnapshot(t, func(d map[string]any) {
				at := e.now.Add(-10 * time.Second)
				observed := at
				if mode == "old-observation" {
					observed = e.now.Add(-3 * time.Minute)
				}
				sample := map[string]any{"status": "fresh", "observed_at": observed, "fresh_until": observed.Add(100 * time.Second), "reason_code": nil}
				if mode == "expired" {
					sample["status"] = "stale"
				}
				sources := d["sources"].(map[string]any)
				sources["gpu_telemetry"] = sample
				n := d["nodes"].([]any)[0].(map[string]any)
				n["sources"] = sources
				if mode == "inventory" {
					sources["inventory"].(map[string]any)["status"] = "stale"
				}
				for _, obj := range []map[string]any{d["summary"].(map[string]any), n} {
					for _, k := range []string{"inventory", "allocations"} {
						src := sources[k].(map[string]any)
						src["observed_at"] = at
						src["fresh_until"] = at.Add(2 * time.Minute)
					}
					if mode != "inconsistent" {
						obj["allocated"].(map[string]any)["gpu_cards"] = 2
						obj["remaining"].(map[string]any)["gpu_cards"] = 0
					}
				}
				ns := model.NamespaceFor(owner)
				if mode == "wrong-user" {
					ns = model.NamespaceFor(other)
				}
				podID := pod.String()
				if mode == "wrong-pod" {
					podID = uuid.NewString()
				}
				p := map[string]any{"namespace": ns, "pod_uid": podID, "node": "lab-t4-01", "gpu_cards": 2, "training_id": task}
				if mode == "wrong-node" {
					p["node"] = "lab-t4-02"
				}
				n["gpu_pods"] = []any{p}
				if mode == "incomplete" {
					n["gpu_devices_complete"] = false
				}
				items := []any{}
				for _, id := range []string{"GPU-1", "GPU-2"} {
					items = append(items, map[string]any{"gpu_uuid": id, "allocation": "allocated", "pod": map[string]any{
						"namespace": ns, "name": "hidden-name", "container": "train", "uid": podID}})
				}
				if mode == "duplicate" {
					items[1] = items[0]
				}
				if mode == "old-assignment" {
					at = at.Add(-3 * time.Minute)
				}
				n["gpu_assignment"] = map[string]any{"status": "fresh", "observed_at": at, "items": items}
			})
			e.srv.Resources = staticResources{raw: raw}
			code, body := e.userDo(t, "GET", gpuLive, admin, nil)
			text := string(body)
			if code != 200 || !strings.Contains(text, "next-queued") || !strings.Contains(text, "waiting_for_node") {
				t.Fatal(code, text)
			}
			want := 0
			if mode == "matched" {
				want = 2
			}
			if strings.Count(text, "edit-owner") != want || strings.Count(text, `"source":"training"`) != want {
				t.Fatal(text)
			}
			if (mode == "inventory") != strings.Contains(text, `"cluster":null`) {
				t.Fatal("unexpected cluster", text)
			}
			for _, s := range []string{"hidden-", "volume-private", "pending-private", "coder-u-", task.String(), pod.String(), "GPU-1", "gpu_pods", "gpu_assignment", "workspace_id"} {
				if strings.Contains(text, s) {
					t.Fatal("leaked", s, text)
				}
			}
			if mode == "matched" {
				student := e.login(t, coder.User{ID: other, Username: "next-queued", Status: "active"})
				code, body = e.userDo(t, "GET", "/api/v2/lab/platform/resources/snapshot", student, nil)
				if code != 200 || bytes.Contains(body, []byte("edit-owner")) || bytes.Contains(body, []byte("occupant")) {
					t.Fatal(code, string(body))
				}
			}
			if mode == "matched" || mode == "wrong-user" || mode == "old-assignment" || mode == "inconsistent" {
				checkHistoryPump(t, e, admin, owner, mode, raw)
			}
		})
	}
}
