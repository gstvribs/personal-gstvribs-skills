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

type OffersCache struct {
	mu      sync.RWMutex
	data    map[string]entry
	ttl     time.Duration
	backend OffersBackend
}

type OffersBackend interface {
	Fetch(customerID string) ([]Offer, error)
}

func NewOffersCache(backend OffersBackend, ttl time.Duration) *OffersCache {
	return &OffersCache{
		data:    make(map[string]entry),
		ttl:     ttl,
		backend: backend,
	}
}

func cacheKey(customerID string) string {
	return "customer:" + customerID
}

// GetOffers returns the offers for a customer, populating the cache if missed or expired.
func (c *OffersCache) GetOffers(customerID string) ([]Offer, error) {
	key := cacheKey(customerID)

	c.mu.RLock()
	cached, found := c.data[key]
	c.mu.RUnlock()

	if found && time.Now().Before(cached.expiresAt) {
		return cached.offers, nil
	}

	// Cache miss or expired — fetch from backend, populate cache, return.
	offers, err := c.backend.Fetch(customerID)
	if err != nil {
		return nil, err
	}
	c.mu.Lock()
	c.data[key] = entry{
		offers:    offers,
		expiresAt: time.Now().Add(c.ttl),
	}
	c.mu.Unlock()
	return offers, nil
}

func (c *OffersCache) Invalidate(customerID string) {
	c.mu.Lock()
	delete(c.data, cacheKey(customerID))
	c.mu.Unlock()
}
