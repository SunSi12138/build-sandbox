package main

import (
	"encoding/json"
	"os"
	"path/filepath"
	"time"
)

type cursor struct {
	Job  job
	Next time.Time
}

func checkpoint(dir string, c cursor) error {
	return publish(filepath.Join(dir, "next.json"), true, func(f *os.File) error { return json.NewEncoder(f).Encode(c) })
}

// A single system timer checks the user schedule. Failed jobs retain the cursor.
func scheduled(o options, now time.Time) error {
	if !o.job.Enabled {
		return nil
	}
	dir := o.configDir()
	b, e := os.ReadFile(filepath.Join(dir, "next.json"))
	var c cursor
	if e == nil {
		if e = json.Unmarshal(b, &c); e != nil {
			return e
		}
	} else if !os.IsNotExist(e) {
		return e
	}
	j := o.job
	if c.Job != j || c.Next.IsZero() {
		c = cursor{j, j.occurrence(now, 0)}
		if e = checkpoint(dir, c); e != nil {
			return e
		}
	}
	if c.Next.After(now) {
		return nil
	}
	var tasks []span
	for !c.Next.After(now) {
		s := j.period(c.Next.In(zone))
		if j.What != "stats" {
			tasks = append(tasks, s)
		}
		if j.What != "list" {
			s.kind = "统计"
			tasks = append(tasks, s)
		}
		c.Next = j.next(c.Next)
	}
	o.due = tasks
	if e = run(o, now); e != nil {
		return e
	}
	return checkpoint(dir, c)
}
