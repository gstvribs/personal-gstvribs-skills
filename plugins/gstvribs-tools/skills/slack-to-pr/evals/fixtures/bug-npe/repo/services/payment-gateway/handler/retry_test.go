package handler

import (
	"context"
	"testing"
)

type stubLookup struct {
	user *User
}

func (s *stubLookup) Get(ctx context.Context, userID string) *User {
	return s.user
}

func TestRetryHandler_Process_ValidUser(t *testing.T) {
	h := NewRetryHandler(&stubLookup{user: &User{ID: "u1", PreferredRegion: "us-west"}})
	res, err := h.Process(context.Background(), &PaymentRequest{UserID: "u1", Amount: 100})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if res.Region != "us-west" {
		t.Fatalf("got region %q, want us-west", res.Region)
	}
}
