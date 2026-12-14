package main

import (
	"testing"
	"time"
)

func TestIntervals(t *testing.T) {
	c := defaults()
	for i, want := range [4]rule{{"09:00", "10:00", "11:00"}, {"12:00", "13:00", "14:00"}, {"14:30", "15:30", "16:30"}, {"17:30", "18:30", "19:30"}} {
		if c.Rules[i] != want {
			t.Fatal(c.Rules)
		}
	}
	a := entry{Work: true, Times: []string{"08:59:59.999", "09:00:00.000", "09:01:00.000", "11:01:00.000", "12:35:00.000", "14:00:59.999", "14:29:59.999", "15:45:00.000", "18:25:00.000", "19:31:00.000"}}
	if err := a.assign(c); err != nil || a.Missing != 0 || a.LateMin != 15 || a.EarlyMin != 5 || a.Unused != 6 || a.Slots[1] != "14:00:59.999" {
		t.Fatal(err, a)
	}
	b := entry{Work: true, Times: []string{"11:00:59.999", "12:00:00.000", "16:30:00.000", "19:30:59.999"}}
	if err := b.assign(c); err != nil || b.Missing != 0 || b.LateMin != 120 || b.EarlyMin != 60 {
		t.Fatal(err, b)
	}
	b = entry{Times: a.Times}
	if err := b.assign(c); err != nil || b.Missing != 0 || b.Unused != 10 {
		t.Fatal(err, b)
	}
	c.Rules[0].End = "12:00"
	if c.validate() == nil {
		t.Fatal("overlap")
	}
}
func TestIdentitiesAndNotes(t *testing.T) {
	s := span{tm("2026-12-07"), tm("2026-12-07"), "补打"}
	data := source{Staff: map[string]string{"1": "同名 #1", "2": "同名 #2", "3": "无卡"}, Rows: []punch{{"1", "同名", s.start.Add(10 * time.Hour)}, {"2", "同名", s.start.Add(13 * time.Hour)}, {"4", "名单外", s.start.Add(15 * time.Hour)}}}
	st := state{Config: defaults(), Edits: map[string]edit{"2026-12-07|1": {Reason: "外出"}}}
	v, e := calculate(s, data, st)
	if e != nil || v.Total.Absent != 1 || v.Total.Filled != 2 || v.Total.Missing != 10 || v.Total.Count != 2 || v.Lines[0].Edit.Reason != "外出" || v.Lines[1].Edit.Reason != "" {
		t.Fatal(e, v)
	}
	st.Config.Include = []string{"2", "3"}
	v, e = calculate(s, data, st)
	if e != nil || v.Total.Count != 1 || len(v.People) != 2 || len(v.Raw) != 1 || v.Raw[0].UID != "2" {
		t.Fatal(e, v)
	}
}
