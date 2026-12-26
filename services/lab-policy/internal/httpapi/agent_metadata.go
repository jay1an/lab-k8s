package httpapi

import "encoding/json"

func findAgentMetadata(raw json.RawMessage, key string) (string, string, bool) {
	var v any
	if json.Unmarshal(raw, &v) != nil {
		return "", "", false
	}
	var walk func(any) (string, string, bool)
	walk = func(x any) (string, string, bool) {
		switch t := x.(type) {
		case map[string]any:
			match := false
			if k, _ := t["key"].(string); k == key {
				match = true
			}
			if desc, ok := t["description"].(map[string]any); ok {
				if k, _ := desc["key"].(string); k == key {
					match = true
				}
			}
			if match {
				if r, ok := t["result"].(map[string]any); ok {
					if errText, _ := r["error"].(string); errText != "" {
						return "", "", false
					}
					val, _ := r["value"].(string)
					collected, _ := r["collected_at"].(string)
					if val != "" && collected != "" {
						return val, collected, true
					}
				}
			}
			for _, child := range t {
				if a, b, ok := walk(child); ok {
					return a, b, ok
				}
			}
		case []any:
			for _, child := range t {
				if a, b, ok := walk(child); ok {
					return a, b, ok
				}
			}
		}
		return "", "", false
	}
	return walk(v)
}
