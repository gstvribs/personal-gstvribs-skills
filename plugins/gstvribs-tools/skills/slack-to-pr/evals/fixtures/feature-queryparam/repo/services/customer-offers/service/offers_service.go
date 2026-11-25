package service

import "example.com/services/customer-offers/handler"

type offersImpl struct{}

func New() *offersImpl {
	return &offersImpl{}
}

func (s *offersImpl) GetOffers(req handler.OffersRequest) ([]handler.Offer, error) {
	// Stub — real impl talks to upstream offer services.
	return []handler.Offer{
		{ID: "promo-1", Title: "10% off"},
		{ID: "standard-1", Title: "Try Standard"},
	}, nil
}
