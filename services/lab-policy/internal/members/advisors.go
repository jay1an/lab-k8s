package members

import (
	"context"
	"crypto/sha256"
	"fmt"
	"sort"
	"strings"

	"github.com/google/uuid"
)

// An opaque selection pins the provider subject through a rename and
// cannot be redirected by reusing the same login name. No stored roster.
type Advisor struct {
	Key      string `json:"key"`
	Username string `json:"username"`
	Name     string `json:"display_name"`
}

func advisorKey(subject uuid.UUID) string {
	nc := fmt.Sprintf("%x", sha256.Sum256([]byte("1_0_"+subject.String())))
	return fmt.Sprintf("%x", sha256.Sum256([]byte("lab-advisor-v1:"+nc)))
}

func (c *Client) Advisors(ctx context.Context) ([]Advisor, error) {
	out := []Advisor{}
	seen := map[string]bool{}
	const size = 50
	for first := 0; first < 5000; first += size {
		var rows []struct {
			User
			First string `json:"firstName"`
			Last  string `json:"lastName"`
		}
		path := fmt.Sprintf("%s/groups/%s/members?first=%d&max=%d&briefRepresentation=false", realm, c.dir.groups["teacher"], first, size)
		if err := c.do(ctx, "GET", path, nil, &rows, 200); err != nil || rows == nil || len(rows) > size {
			return nil, ErrDirectory
		}
		for _, row := range rows {
			if !row.Enabled || row.ServiceClient != "" || row.Federation != "" || !row.Verified || !ValidUsername(row.Username) {
				continue
			}
			if seen[row.Username] || row.ID == uuid.Nil {
				return nil, ErrDirectory
			}
			seen[row.Username] = true
			name := strings.TrimSpace(row.First + " " + row.Last)
			if name == row.Username {
				name = ""
			}
			out = append(out, Advisor{Key: advisorKey(row.ID), Username: row.Username, Name: name})
		}
		if len(rows) < size {
			sort.Slice(out, func(i, j int) bool { return out[i].Username < out[j].Username })
			return out, nil
		}
	}
	return nil, ErrDirectory
}
