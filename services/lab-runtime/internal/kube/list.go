package kube

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/url"
)

// ListObjects requires a complete inventory. A missing collection must not
// become evidence that an object disappeared.
func (c *Client) ListObjects(ctx context.Context, r Resource, namespace, selector string) ([]map[string]any, error) {
	items, present, err := c.ListObjectsPresent(ctx, r, namespace, selector)
	if err != nil {
		return nil, err
	}
	if !present {
		return nil, fmt.Errorf("missing %s list", r.Plural)
	}
	return items, nil
}

type collectionPage struct {
	Items    []map[string]any `json:"items"`
	Metadata struct {
		Version   string `json:"resourceVersion"`
		Continue  string `json:"continue"`
		Remaining *int64 `json:"remainingItemCount"`
	} `json:"metadata"`
}

// ListObjectsPresent preserves the distinction between an omitted items
// field and an empty array. A page token must lead to the same snapshot.
// If expired, the caller retries the whole list on the next pass.
func (c *Client) ListObjectsPresent(ctx context.Context, r Resource, namespace, selector string) ([]map[string]any, bool, error) {
	ctx, cancel := context.WithTimeout(ctx, c.timeout())
	defer cancel()
	query := url.Values{"limit": {"256"}}
	if selector != "" {
		query.Set("labelSelector", selector)
	}
	base := pathFor(r, namespace, "")
	seenTokens := map[string]bool{}
	seenUIDs := map[string]bool{}
	all := []map[string]any{}
	version := ""
	// Keep the previous memory budget for a whole list, not for each page.
	remaining := responseLimit
	for {
		path := base + "?" + query.Encode()
		status, data, err := c.do(ctx, http.MethodGet, path, "", nil)
		if err != nil {
			return nil, false, err
		}
		if status != http.StatusOK {
			return nil, false, statusError(http.MethodGet, base, status, data)
		}
		remaining -= len(data)
		if remaining < 0 {
			return nil, false, fmt.Errorf("%s inventory exceeds %d bytes", r.Plural, responseLimit)
		}
		var page collectionPage
		if err := json.Unmarshal(data, &page); err != nil {
			return nil, false, fmt.Errorf("decode %s: %w", base, err)
		}
		m := page.Metadata
		if page.Items == nil {
			if len(seenTokens) == 0 {
				return nil, false, nil
			}
			return nil, false, fmt.Errorf("missing %s items after continuation", r.Plural)
		}
		if len(seenTokens) > 0 && version != m.Version {
			return nil, false, fmt.Errorf("%s version changed between pages", r.Plural)
		}
		for _, row := range page.Items {
			metadata, _ := row["metadata"].(map[string]any)
			ns, _ := metadata["namespace"].(string)
			uid, _ := metadata["uid"].(string)
			if len(metadata) == 0 || (ns != "" && namespace != "" && ns != namespace) || seenUIDs[uid] {
				return nil, false, fmt.Errorf("ambiguous %s list entry", r.Plural)
			}
			if uid != "" {
				seenUIDs[uid] = true
			}
		}
		all = append(all, page.Items...)
		if m.Continue == "" {
			if m.Remaining != nil && *m.Remaining != 0 {
				return nil, false, fmt.Errorf("incomplete %s list without continuation", r.Plural)
			}
			return all, true, nil
		}
		if m.Version == "" || seenTokens[m.Continue] {
			return nil, false, fmt.Errorf("invalid %s list continuation", r.Plural)
		}
		seenTokens[m.Continue] = true
		version = m.Version
		query.Set("continue", m.Continue)
	}
}
