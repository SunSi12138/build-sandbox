package main

import (
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestTrigger(t *testing.T) {
	j := initialPrefs().Job
	mon := tm("2026-12-14")
	if !j.next(mon).Equal(mon.Add(8*time.Hour)) || !j.next(mon.Add(8*time.Hour)).Equal(plus(mon, 7).Add(8*time.Hour)) {
		t.Fatal("Monday trigger")
	}
	j.Weekday = 7
	if date(j.next(mon)) != "2026-12-20" || j.period(j.next(mon)).name() != "考勤周报_2026-12-07_2026-12-13.pdf" {
		t.Fatal("week")
	}
	j.Cycle = "month"
	j.Monthday = 31
	if date(j.next(tm("2028-02-01"))) != "2028-02-29" || j.period(tm("2028-03-31")).name() != "考勤月报_2028-02-01_2028-02-29.pdf" {
		t.Fatal("month")
	}
	j.Cycle = "day"
	if j.period(mon).name() != "考勤日报_2026-12-13_2026-12-13.pdf" {
		t.Fatal("day")
	}
}
func TestRetryAndIndependentStats(t *testing.T) {
	j := initialPrefs().Job
	j.Cycle = "day"
	j.What = "both"
	o := options{auto: true, profile: t.TempDir(), out: t.TempDir(), job: j, local: filepath.Join(t.TempDir(), "missing.db")}
	mon := tm("2026-12-14")
	if e := scheduled(o, mon); e != nil {
		t.Fatal(e)
	}
	if e := scheduled(o, mon.Add(8*time.Hour)); e == nil {
		t.Fatal("missing input accepted")
	}
	for i := 0; i < 3; i++ {
		s := j.period(plus(mon, i))
		s.kind = "统计"
		fake(t, o.out, s)
	}
	if last, _, err := history(o.out, plus(mon, 3)); err != nil || !last.IsZero() {
		t.Fatal(last, err)
	}
	if e := scheduled(o, plus(mon, 3)); e == nil {
		t.Fatal("skipped overdue forms")
	}
	for i := 0; i < 3; i++ {
		fake(t, o.out, j.period(plus(mon, i)))
	}
	if e := scheduled(o, plus(mon, 3)); e != nil {
		t.Fatal(e)
	}
	os.Remove(filepath.Join(o.out, j.period(mon).name()))
	if e := scheduled(o, plus(mon, 3)); e != nil {
		t.Fatal(e)
	}
	o.job.Enabled = false
	if e := scheduled(o, plus(mon, 5)); e != nil {
		t.Fatal(e)
	}
}

func TestMergeNotes(t *testing.T) {
	dir := t.TempDir()
	st := state{Config: defaults(), Edits: map[string]edit{"2026-12-07|42": {Reason: "外出", Extra: "值班"}}}
	if err := save(dir, &st); err != nil {
		t.Fatal(err)
	}
	loaded, err := load(dir)
	if err != nil || loaded.Edits["2026-12-07|42"].Reason != "外出，值班" || loaded.Edits["2026-12-07|42"].Extra != "" {
		t.Fatal(err)
	}
}

func TestWakePlan(t *testing.T) {
	p := initialPrefs()
	friday := tm("2026-12-11").Add(17 * time.Hour)
	if p.nextWake(friday) != 0 || p.WakeMinutes != 5 {
		t.Fatal("RTC must default to off with a five-minute lead")
	}
	p.Wake = true
	expect := func(now, want time.Time) {
		t.Helper()
		if got := time.Unix(p.nextWake(now), 0); !got.Equal(want) {
			t.Fatalf("at %v: got %v, want %v", now, got.In(zone), want)
		}
	}
	mon := tm("2026-12-14").Add(7*time.Hour + 55*time.Minute)
	expect(friday, mon)
	expect(mon.Add(-time.Second), mon)
	expect(mon, plus(mon, 7))
	expect(mon.Add(time.Minute), plus(mon, 7))
	p.Job.At = "00:03"
	p.WakeMinutes = 10
	expect(friday, tm("2026-12-14").Add(-7*time.Minute))
	p.Job.Cycle = "month"
	p.Job.Monthday = 31
	expect(tm("2028-02-10"), tm("2028-02-29").Add(-7*time.Minute))
	p.Job.Cycle = "day"
	expect(tm("2026-12-31"), tm("2027-01-01").Add(-7*time.Minute))
	p.Job.Enabled = false
	if p.nextWake(friday) != 0 {
		t.Fatal("disabled export must cancel wake")
	}
	p.WakeMinutes = 0
	if p.validate() == nil {
		t.Fatal("invalid lead accepted")
	}
}
