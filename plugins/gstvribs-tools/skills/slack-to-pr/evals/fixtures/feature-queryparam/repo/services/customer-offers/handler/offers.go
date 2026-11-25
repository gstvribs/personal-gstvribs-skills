package handler

import (
	"encoding/json"
	"net/http"
	"strconv"
)

type OffersRequest struct {
	CustomerID string
	Limit      int
}

type Offer struct {
	ID    string `json:"id"`
	Title string `json:"title"`
}

type OffersService interface {
	GetOffers(req OffersRequest) ([]Offer, error)
}

type OffersHandler struct {
	svc OffersService
}

func NewOffersHandler(svc OffersService) *OffersHandler {
	return &OffersHandler{svc: svc}
}

// ServeHTTP handles GET /v1/customers/offers
func (h *OffersHandler) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	q := r.URL.Query()
	req := OffersRequest{
		CustomerID: q.Get("customer_id"),
	}
	if l := q.Get("limit"); l != "" {
		if n, err := strconv.Atoi(l); err == nil {
			req.Limit = n
		}
	}

	offers, err := h.svc.GetOffers(req)
	if err != nil {
		http.Error(w, err.Error(), http.StatusInternalServerError)
		return
	}
	_ = json.NewEncoder(w).Encode(offers)
}
