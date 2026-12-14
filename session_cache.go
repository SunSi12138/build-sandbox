package main

import (
	"fmt"
	"sort"
	"time"
)

// Only the validated roster and punch records survive the temporary SQLite copy.
// This cache belongs to one desktop process. The scheduler always obtains a new snapshot.
const reuseFor = 30 * time.Minute

type device struct {
	server, share, path, local string
	guest                      bool
}

func endpoint(o options) device { return device{o.addr, o.share, o.path, o.local, o.guest} }

type localCopy struct {
	when   time.Time
	device device
	src    source
}

func (c *localCopy) valid(o options, now time.Time) bool {
	return c != nil && c.device == endpoint(o) && !now.Before(c.when) &&
		now.Sub(c.when) < reuseFor && day(now).Equal(day(c.when))
}
func (c *localCopy) forPeriod(s span) source {
	src := c.src
	pos := func(t time.Time) int {
		return sort.Search(len(src.Rows), func(i int) bool { return !src.Rows[i].At.Before(t) })
	}
	a, b := pos(s.start), pos(plus(s.end, 1))
	src.Rows = src.Rows[a:b:b]
	missing := 0
	for _, r := range src.Rows {
		if _, ok := src.Staff[r.UID]; !ok {
			missing++
		}
	}
	src.Info = fmt.Sprintf("设备名单 %d 人，本期名单外 %d 条只保留明细。", len(src.Staff), missing)
	return src
}
func download(o options) (*localCopy, error) {
	started := time.Now()
	db, clean, err := snapshot(o)
	if err != nil {
		return nil, err
	}
	defer clean()
	// The same bounds are validated by query. Last day includes 23:59:59.999.
	src, err := fetch(db, span{time.Date(2000, 1, 1, 0, 0, 0, 0, zone), time.Date(2099, 12, 31, 0, 0, 0, 0, zone), "同步"})
	if err != nil {
		return nil, err
	}
	return &localCopy{started, endpoint(o), src}, nil
}

type pendingSync struct {
	key  device
	done chan struct{}
	copy *localCopy
	err  error
}
type sessionCache struct {
	current   *localCopy
	pending   *pendingSync
	tested    *localCopy
	lastError string
}

func (c *sessionCache) switchTo(o options) {
	if c.pending != nil && c.pending.key != endpoint(o) {
		c.pending = nil
	}
	if c.current != nil && c.current.device != endpoint(o) {
		c.current = nil
	}
	if c.tested.valid(o, time.Now()) {
		c.current = c.tested
	}
	c.tested = nil
	c.lastError = ""
}
func (c *sessionCache) warm(o options) {
	if c.current.valid(o, time.Now()) || c.pending != nil {
		return
	}
	p := &pendingSync{key: endpoint(o), done: make(chan struct{})}
	c.pending = p
	c.lastError = ""
	go func() {
		defer close(p.done)
		p.copy, p.err = download(o)
	}()
}
func (c *sessionCache) finish(wait bool) (*localCopy, error) {
	p := c.pending
	if p == nil {
		return c.current, nil
	}
	if wait {
		<-p.done
	} else {
		select {
		case <-p.done:
		default:
			return nil, nil
		}
	}
	c.pending = nil
	if p.err != nil {
		c.lastError = p.err.Error()
		return nil, p.err
	}
	c.lastError = ""
	c.current = p.copy
	return c.current, nil
}
func (c *sessionCache) read(o options, force bool) (*localCopy, error) {
	if c.pending != nil && c.pending.key == endpoint(o) {
		return c.finish(true)
	}
	if !force && c.current.valid(o, time.Now()) {
		return c.current, nil
	}
	v, e := download(o)
	if e != nil {
		c.lastError = e.Error()
		return nil, e
	}
	c.current = v
	c.lastError = ""
	return v, nil
}
func (d *desktop) stateOfSync(r *reply) {
	d.cache.finish(false)
	r.Syncing = d.cache.pending != nil
	r.SyncError = d.cache.lastError
	c := d.cache.current
	if d.data != nil && d.viewCopy != nil {
		c = d.viewCopy
	}
	if c != nil {
		r.Synced = c.when.In(zone).Format("01-02 15:04:05")
	}
}
