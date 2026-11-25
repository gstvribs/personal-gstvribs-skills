package cache

import (
	"sync"
	"time"
)

type Offer struct {
	ID    string
	Title string
}

type entry struct {
	offers    []Offer
	expiresAt time.Time
}

type OffersBackend interface {
	Fetch(customerID string) ([]Offer, error)
}

type OffersCache struct {
	mu      sync.RWMutex
	data    map[string]entry
	ttl     time.Duration
	backend OffersBackend
}

func NewOffersCache(backend OffersBackend, ttl time.Duration) *OffersCache {
	return &OffersCache{
		data:    make(map[string]entry),
		ttl:     ttl,
		backend: backend,
	}
}

func (c *OffersCache) GetOffers(customerID string) ([]Offer, error) {
	c.mu.RLock()
	cached, found := c.data["customer:"+customerID]
	c.mu.RUnlock()

	if found && time.Now().Before(cached.expiresAt) {
		return cached.offers, nil
	}

	offers, err := c.backend.Fetch(customerID)
	if err != nil {
		return nil, err
	}
	c.mu.Lock()
	c.data["customer:"+customerID] = entry{offers: offers, expiresAt: time.Now().Add(c.ttl)}
	c.mu.Unlock()
	return offers, nil
}
