package model

import (
	"fmt"
	"net/http"
)

// Code is a stable machine-readable business error code. Clients branch on it,
// never on the message text.
type Code string

const (
	CodeAccessDenied        Code = "ACCESS_DENIED"
	CodeUnauthenticated     Code = "UNAUTHENTICATED"
	CodeNotFound            Code = "NOT_FOUND"
	CodeValidationFailed    Code = "VALIDATION_FAILED"
	CodeConflict            Code = "CONFLICT"
	CodeIdempotencyMismatch Code = "IDEMPOTENCY_MISMATCH"
	CodeApprovalRequired    Code = "APPROVAL_REQUIRED"
	CodeQuotaExceeded       Code = "QUOTA_EXCEEDED"
	CodeHomeNotReady        Code = "HOME_NOT_READY"
	CodeGrantExpired        Code = "GRANT_EXPIRED"
	CodeGrantRevoked        Code = "GRANT_REVOKED"
	CodeStorageUnavailable  Code = "STORAGE_UNAVAILABLE"
	CodeNoCapacity          Code = "NO_CAPACITY"
	CodeRateLimited         Code = "RATE_LIMITED"
	CodeUnavailable         Code = "UNAVAILABLE"
	CodeInternal            Code = "INTERNAL"
)

// HTTPStatus maps every code to the status the contract promises.
func (c Code) HTTPStatus() int {
	switch c {
	case CodeUnauthenticated:
		return http.StatusUnauthorized
	case CodeAccessDenied:
		return http.StatusForbidden
	case CodeNotFound:
		return http.StatusNotFound
	case CodeValidationFailed:
		return http.StatusBadRequest
	case CodeConflict, CodeIdempotencyMismatch, CodeQuotaExceeded, CodeGrantExpired, CodeGrantRevoked:
		return http.StatusConflict
	case CodeApprovalRequired, CodeHomeNotReady, CodeNoCapacity:
		return http.StatusUnprocessableEntity
	case CodeRateLimited:
		return http.StatusTooManyRequests
	case CodeStorageUnavailable, CodeUnavailable:
		return http.StatusServiceUnavailable
	default:
		return http.StatusInternalServerError
	}
}

// Error is the single error shape returned by the API.
type Error struct {
	Code      Code           `json:"code"`
	Message   string         `json:"message"`
	RequestID string         `json:"request_id,omitempty"`
	Details   map[string]any `json:"details,omitempty"`
	Retryable bool           `json:"retryable,omitempty"`
}

func (e *Error) Error() string { return string(e.Code) + ": " + e.Message }

func NewError(c Code, format string, args ...any) *Error {
	return &Error{Code: c, Message: fmt.Sprintf(format, args...)}
}

func (e *Error) WithDetail(key string, value any) *Error {
	if e.Details == nil {
		e.Details = map[string]any{}
	}
	e.Details[key] = value
	return e
}

func (e *Error) WithRetryable() *Error { e.Retryable = true; return e }
