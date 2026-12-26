package members

import (
	"context"
	"errors"
	"net/url"
	"regexp"
	"strings"
	"unicode"
	"unicode/utf8"

	"github.com/google/uuid"
)

var loginName = regexp.MustCompile("^[a-z0-9]+(-[a-z0-9]+)*$")

func ValidUsername(name string) bool {
	switch name {
	case "me", "new", "create", "admin", "root", "coder", "keycloak", "system", "default":
		return false
	}
	return len(name) >= 3 && len(name) <= 32 && loginName.MatchString(name) && !strings.HasPrefix(name, "service-account-")
}

func ValidPassword(value string) bool {
	length := utf8.RuneCountInString(value)
	return length >= 5 && length <= 128 && strings.TrimSpace(value) == value && strings.IndexFunc(value, unicode.IsControl) < 0
}

func ValidName(value string) bool {
	return utf8.RuneCountInString(value) <= 64 && strings.IndexFunc(value, func(r rune) bool {
		return !unicode.IsLetter(r) && !unicode.IsMark(r) && !unicode.IsDigit(r) && !strings.ContainsRune(" ·.'-", r)
	}) < 0
}

// The verified address is only a cross-system binding. Its random local
// part is independent of the public request ID and the reusable login name.
func Address(binding uuid.UUID) string {
	return "m-" + binding.String() + "@users.coder.invalid"
}

type Target struct {
	Username string
	Name     string
	Role     string
	Binding  uuid.UUID
	ID       uuid.UUID
}

type User struct {
	ID            uuid.UUID `json:"id"`
	Username      string    `json:"username"`
	First         string    `json:"firstName"`
	Last          string    `json:"lastName"`
	Email         string    `json:"email"`
	Verified      bool      `json:"emailVerified"`
	Enabled       bool      `json:"enabled"`
	Actions       []string  `json:"requiredActions"`
	ServiceClient string    `json:"serviceAccountClientId"`
	Federation    string    `json:"federationLink"`
}

func (c *Client) find(ctx context.Context, name string) (*User, error) {
	var rows []User
	path := realm + "/users?exact=true&max=2&username=" + url.QueryEscape(name)
	if err := c.do(ctx, "GET", path, nil, &rows, 200); err != nil || rows == nil {
		return nil, ErrDirectory
	}
	if len(rows) == 0 {
		return nil, nil
	}
	if len(rows) != 1 || rows[0].ID == uuid.Nil || rows[0].Username != name {
		return nil, ErrMismatch
	}
	return &rows[0], nil
}

func (c *Client) Available(ctx context.Context, name string) error {
	found, err := c.find(ctx, name)
	if err != nil {
		return err
	}
	if found != nil {
		return ErrTaken
	}
	return nil
}

func groupName(role string) string {
	if role == "student" {
		return "/lab-students"
	}
	if role == "teacher" {
		return "/lab-teachers"
	}
	return ""
}

// Both name fields are used in the login profile. Avoid repeating the
// courtesy title when Coder and Cloud join them for display.
func profileName(t Target) (string, string) {
	label := "同学"
	if t.Role == "teacher" {
		label = "老师"
	}
	first := strings.TrimSpace(strings.TrimSuffix(t.Name, label))
	if first == "" {
		// An account handle is usable for login and drafts, but must not
		// pass for a person's name in an archive. @ cannot occur in ValidName.
		first = "@" + t.Username
	}
	return first, label
}

// Stage creates a disabled identity. Resumption is allowed only for this
// registration's random binding. Never take ownership of a name collision.
func (c *Client) Stage(ctx context.Context, t Target) (*User, error) {
	if !ValidUsername(t.Username) || !ValidName(t.Name) || groupName(t.Role) == "" || t.Binding == uuid.Nil {
		return nil, ErrMismatch
	}
	found, err := c.find(ctx, t.Username)
	if err != nil {
		return nil, err
	}
	if found == nil {
		if t.ID != uuid.Nil {
			return nil, ErrMismatch
		}
		first, label := profileName(t)
		data := map[string]any{"username": t.Username, "email": Address(t.Binding), "emailVerified": true,
			"enabled": false, "firstName": first, "lastName": label, "groups": []string{groupName(t.Role)}}
		if err := c.do(ctx, "POST", realm+"/users", data, nil, 201); err != nil {
			return nil, err
		}
		found, err = c.find(ctx, t.Username)
		if err != nil || found == nil {
			return nil, ErrDirectory
		}
	}
	if t.ID != uuid.Nil && found.ID != t.ID {
		return nil, ErrMismatch
	}
	t.ID = found.ID
	return c.Verify(ctx, t)
}

// Verify re-reads the exact immutable identity and the complete group list.
// A promoted administrator, service user or renamed account is never reset.
func (c *Client) Verify(ctx context.Context, t Target) (*User, error) {
	if t.ID == uuid.Nil || t.Binding == uuid.Nil || groupName(t.Role) == "" {
		return nil, ErrMismatch
	}
	path := realm + "/users/" + t.ID.String()
	var u User
	if err := c.do(ctx, "GET", path, nil, &u, 200); err != nil {
		return nil, err
	}
	if u.ID != t.ID || u.Username != t.Username || u.Email != Address(t.Binding) || !u.Verified ||
		u.ServiceClient != "" || u.Federation != "" {
		return nil, ErrMismatch
	}
	var groups []struct {
		ID   uuid.UUID
		Path string
	}
	if err := c.do(ctx, "GET", path+"/groups?max=2", nil, &groups, 200); err != nil {
		return nil, err
	}
	if len(groups) != 1 || groups[0].ID != c.dir.groups[t.Role] || groups[0].Path != groupName(t.Role) {
		return nil, ErrMismatch
	}
	return &u, nil
}

// Activate supplies a password and enables the identity in one Keycloak
// transaction. Password changes on enabled accounts use a separate action.
func (c *Client) Activate(ctx context.Context, t Target, value string) error {
	current, err := c.Verify(ctx, t)
	if err != nil {
		return err
	}
	if current.Enabled || !ValidPassword(value) {
		return ErrMismatch
	}
	data := map[string]any{"enabled": true, "credentials": []any{temporary(value)}}
	if err = c.do(ctx, "PUT", realm+"/users/"+t.ID.String(), data, nil, 204); err != nil {
		if errors.Is(err, errRejected) {
			return ErrPassword
		}
		return err
	}
	return c.checkActive(ctx, t)
}

func temporary(value string) map[string]any {
	return map[string]any{"type": "password", "value": value, "temporary": true}
}

func (c *Client) Reset(ctx context.Context, t Target, value string) error {
	current, err := c.Verify(ctx, t)
	if err != nil {
		return err
	}
	if !current.Enabled || !ValidPassword(value) {
		return ErrMismatch
	}
	if err = c.do(ctx, "PUT", realm+"/users/"+t.ID.String()+"/reset-password", temporary(value), nil, 204); err != nil {
		if errors.Is(err, errRejected) {
			return ErrPassword
		}
		return err
	}
	return c.checkActive(ctx, t)
}

func (c *Client) checkActive(ctx context.Context, t Target) error {
	u, err := c.Verify(ctx, t)
	if err != nil {
		return err
	}
	if u.Enabled {
		for _, action := range u.Actions {
			if action == "UPDATE_PASSWORD" {
				return nil
			}
		}
	}
	return ErrDirectory
}
