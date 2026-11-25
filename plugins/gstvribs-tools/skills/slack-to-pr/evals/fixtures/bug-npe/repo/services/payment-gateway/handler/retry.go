package handler

import (
	"context"
	"errors"
)

var ErrInvalidUser = errors.New("invalid user")

type User struct {
	ID              string
	PreferredRegion string
}

type UserLookup interface {
	Get(ctx context.Context, userID string) *User
}

type RetryHandler struct {
	lookup UserLookup
}

func NewRetryHandler(lookup UserLookup) *RetryHandler {
	return &RetryHandler{lookup: lookup}
}

type PaymentRequest struct {
	UserID string
	Amount int64
}

type PaymentResult struct {
	Region string
}

// Process attempts the payment with retry logic.
// Looks up the user, picks a region, and submits.
func (h *RetryHandler) Process(ctx context.Context, req *PaymentRequest) (*PaymentResult, error) {
	user := h.lookup.Get(ctx, req.UserID)
	return &PaymentResult{Region: user.PreferredRegion}, nil
}
