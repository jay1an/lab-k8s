package httpapi

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"time"

	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/coderaccess"
	"lab.internal/lab-policy/internal/model"
)

const (
	maxUpstreamBody = 2 << 20
	// maxSafeInteger keeps every number inside the JavaScript safe range.
	maxSafeInteger = int64(9007199254740991)
)

var errBadUpstream = errors.New("upstream response is not usable")

func decodeStrict(raw json.RawMessage, out any) error {
	if len(raw) == 0 || len(raw) > maxUpstreamBody {
		return fmt.Errorf("%w: size %d", errBadUpstream, len(raw))
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	if err := dec.Decode(out); err != nil {
		return fmt.Errorf("%w: %v", errBadUpstream, err)
	}
	var extra any
	if err := dec.Decode(&extra); err != io.EOF {
		return fmt.Errorf("%w: trailing data", errBadUpstream)
	}
	return nil
}

// objectKeys decodes a JSON object into raw fields and returns
// its members, so required fields can be distinguished from zero values.
func objectKeys(raw json.RawMessage, ctx string) (map[string]json.RawMessage, error) {
	var m map[string]json.RawMessage
	if err := json.Unmarshal(raw, &m); err != nil {
		return nil, fmt.Errorf("%w: %s is not an object", errBadUpstream, ctx)
	}
	return m, nil
}

func requireKeys(m map[string]json.RawMessage, ctx string, keys ...string) error {
	for _, k := range keys {
		if _, ok := m[k]; !ok {
			return fmt.Errorf("%w: %s is missing %q", errBadUpstream, ctx, k)
		}
	}
	return nil
}

func requireObject(m map[string]json.RawMessage, ctx, key string) (map[string]json.RawMessage, error) {
	raw, ok := m[key]
	if !ok {
		return nil, fmt.Errorf("%w: %s is missing %q", errBadUpstream, ctx, key)
	}
	return objectKeys(raw, ctx+"."+key)
}

func isNull(raw json.RawMessage) bool { return string(bytes.TrimSpace(raw)) == "null" }

func isNumber(raw json.RawMessage) bool {
	if isNull(raw) {
		return false
	}
	var n json.Number
	return json.Unmarshal(raw, &n) == nil
}

func isString(raw json.RawMessage) bool {
	if isNull(raw) {
		return false
	}
	var v string
	return json.Unmarshal(raw, &v) == nil
}

func isBool(raw json.RawMessage) bool {
	if isNull(raw) {
		return false
	}
	var v bool
	return json.Unmarshal(raw, &v) == nil
}

// requireNumbers rejects a missing, null or non-numeric value. A key being
// present is not enough: null must never decode into a zero amount.
func requireNumbers(m map[string]json.RawMessage, ctx string, keys ...string) error {
	for _, k := range keys {
		raw, ok := m[k]
		if !ok {
			return fmt.Errorf("%w: %s is missing %q", errBadUpstream, ctx, k)
		}
		if !isNumber(raw) {
			return fmt.Errorf("%w: %s.%s is not a number", errBadUpstream, ctx, k)
		}
	}
	return nil
}

func requireArray(m map[string]json.RawMessage, ctx, key string) ([]json.RawMessage, error) {
	raw, ok := m[key]
	if !ok {
		return nil, fmt.Errorf("%w: %s is missing %q", errBadUpstream, ctx, key)
	}
	var arr []json.RawMessage
	if err := json.Unmarshal(raw, &arr); err != nil {
		return nil, fmt.Errorf("%w: %s.%s is not an array", errBadUpstream, ctx, key)
	}
	return arr, nil
}

func validRFC3339(v string) bool {
	_, err := time.Parse(time.RFC3339, v)
	return err == nil
}

func mapReaderError(err error) error {
	if errors.Is(err, coder.ErrNotFound) {
		return model.NewError(model.CodeNotFound, "the object was not found")
	}
	if errors.Is(err, coderaccess.ErrInvalidRequest) {
		return model.NewError(model.CodeValidationFailed, "the request input is not valid")
	}
	return model.NewError(model.CodeUnavailable, "the upstream resource data is unavailable").WithRetryable()
}
