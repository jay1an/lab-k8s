package members

import (
	"context"
	"errors"
	"net/http"
	"strings"
	"unicode"
)

// Names are optional at registration. A later correction must contain a
// name, not just the courtesy title or the account's default identifier.
func ValidCorrection(t Target, name string) bool {
	if !ValidName(name) || name != strings.TrimSpace(name) {
		return false
	}
	t.Name = name
	first, _ := profileName(t)
	return !strings.HasPrefix(first, "@") && !strings.EqualFold(first, t.Username) &&
		first != "同学" && first != "老师" && strings.IndexFunc(first, unicode.IsLetter) >= 0
}

// NameCurrent reads the exact bound user and group. A change made elsewhere
// is not overwritten. Only a recorded operation can resume from the new value.
func (c *Client) NameCurrent(ctx context.Context, t Target, name string, pending bool) (bool, error) {
	user, err := c.Verify(ctx, t)
	if err != nil {
		return false, err
	}
	if !user.Enabled {
		return false, ErrMismatch
	}
	first, last := profileName(t)
	// Before explicit account handles, unnamed accounts used the bare
	// login followed by the same title. Only accept this exact legacy form.
	old := user.Last == last && (user.First == first || first == "@"+t.Username && user.First == t.Username)
	t.Name = name
	first, last = profileName(t)
	updated := user.First == first && user.Last == last
	if !old && !(updated && pending) {
		return false, ErrMismatch
	}
	return updated, nil
}

// UpdateName only changes these two public profile attributes. Never send
// back a complete representation, which could overwrite a password reset,
// account suspension or group changes. The caller records intent first.
func (c *Client) UpdateName(ctx context.Context, t Target, name string) error {
	if !ValidCorrection(t, name) {
		return ErrName
	}
	done, err := c.NameCurrent(ctx, t, name, true)
	if err != nil || done {
		return err
	}
	next := t
	next.Name = name
	first, last := profileName(next)
	body := map[string]string{"firstName": first, "lastName": last}
	err = c.do(ctx, http.MethodPut, realm+"/users/"+t.ID.String(), body, nil, http.StatusNoContent)
	if err != nil && !errors.Is(err, errRejected) {
		return err
	}
	confirmed, readErr := c.NameCurrent(ctx, t, name, true)
	if readErr != nil {
		return readErr
	}
	if confirmed {
		return nil
	}
	if errors.Is(err, errRejected) {
		return ErrName
	}
	return ErrDirectory
}
