package httpapi_test

import (
	"context"
	"encoding/json"
	"net/http"
	"net/url"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
)

func TestGrantStateIsFilteredBeforePaging(t *testing.T) {
	e := newEnv(t)
	ctx := context.Background()
	owner, admin := uuid.New(), uuid.New()
	for id, username := range map[uuid.UUID]string{owner: "page-owner", admin: "page-admin"} {
		if _, err := e.st.EnsureSubject(ctx, id, username, ""); err != nil {
			t.Fatal(err)
		}
	}
	if err := e.st.BootstrapAdmin(ctx, admin, "page-admin"); err != nil {
		t.Fatal(err)
	}
	userToken := e.login(t, coder.User{ID: owner, Username: "page-owner", Status: "active"})
	adminToken := e.login(t, coder.User{ID: admin, Username: "page-admin", Status: "active"})
	from, until := e.now.Add(-time.Hour), e.now.Add(time.Hour)
	cases := []struct {
		user       uuid.UUID
		start, end time.Time
		used       int
		revoked    *time.Time
	}{
		{owner, from, until, 0, nil}, {owner, e.now, until, 0, nil}, {admin, from, until, 0, nil},
		{owner, from, until, 1, nil}, {owner, from, e.now, 1, nil}, {owner, until, until.Add(time.Hour), 0, nil},
		{owner, from, e.now, 0, &from},
	}
	wanted := map[model.GrantState][]uuid.UUID{}
	for i, grant := range cases {
		id, req := uuid.New(), uuid.New()
		if _, err := e.st.Pool().Exec(ctx, `INSERT INTO access_requests(id,subject_id,status,pool_id,cpu_millicores,memory_bytes,gpu_standard,gpu_premium,duration_seconds) VALUES ($1,$2,'APPROVED','cpu',1000,2147483648,0,0,3600)`, req, grant.user); err != nil {
			t.Fatal(err)
		}
		if _, err := e.st.Pool().Exec(ctx, `INSERT INTO grants (id,subject_id,request_id,pool_id,max_cpu,max_memory,max_gpu_standard,max_gpu_premium,max_uses,max_concurrent,uses_consumed,valid_from,valid_until,revoked_at,created_by,created_at)
     VALUES ($1,$2,$3,'cpu',1000,2147483648,0,0,1,1,$4,$5,$6,$7,$8,$9)`,
			id, grant.user, req, grant.used, grant.start, grant.end, grant.revoked, admin, from.Add(time.Duration(i)*time.Second)); err != nil {
			t.Fatal(err)
		}
		if grant.user == owner {
			g := model.Grant{MaxUses: 1, UsesConsumed: grant.used, ValidFrom: grant.start, ValidUntil: grant.end, RevokedAt: grant.revoked}
			state := g.StateAt(e.now)
			wanted[state] = append([]uuid.UUID{id}, wanted[state]...)
		}
	}
	for _, route := range []struct{ path, token string }{
		{"/api/v2/lab/platform/me/grants?subject_id=" + admin.String(), userToken},
		{"/api/v2/lab/platform/admin/grants?subject_id=" + owner.String(), adminToken},
	} {
		for state, ids := range wanted {
			cursor := ""
			for i, id := range ids {
				code, body := e.userDo(t, http.MethodGet, route.path+"&limit=1&state="+string(state)+"&cursor="+url.QueryEscape(cursor), route.token, nil)
				var page struct {
					Items []struct {
						ID    uuid.UUID
						State model.GrantState
					}
					Next string `json:"next_cursor"`
				}
				if code != 200 || json.Unmarshal(body, &page) != nil || len(page.Items) != 1 || page.Items[0].ID != id || page.Items[0].State != state || (i+1 < len(ids)) != (page.Next != "") {
					t.Fatalf("page %s %d: %d %s", state, i, code, body)
				}
				cursor = page.Next
			}
		}
		if code, _ := e.userDo(t, http.MethodGet, route.path+"&state=invalid", route.token, nil); code != 400 {
			t.Fatalf("invalid state: %d", code)
		}
	}
}
