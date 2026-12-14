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

func TestRestThreshold(t *testing.T) {
	sat := tm("2026-12-12")
	s := span{sat, plus(sat, 1), "周报"}
	src := source{Staff: map[string]string{}}
	for _, id := range []string{"A", "B", "C", "D", "E", "F", "G"} {
		src.Staff[id] = id
		if id <= "E" {
			src.Rows = append(src.Rows, punch{id, id, sat.Add(10 * time.Hour)})
		}
	}
	src.Rows = append(src.Rows, punch{"A", "A", sat.Add(13 * time.Hour)}, punch{"X", "X", sat.Add(11 * time.Hour)})
	st := state{Config: defaults(), Edits: map[string]edit{}}
	check := func(days, absent, missing, unused int) report {
		t.Helper()
		v, err := calculate(s, src, st)
		if err != nil {
			t.Fatal(err)
		}
		total := v.Total
		if total.Days != days || total.Absent != absent || total.Missing != missing || total.Unused != unused {
			t.Fatalf("unexpected totals: %+v", total)
		}
		return v
	}
	v := check(0, 0, 0, 6) // five people, one repeat, one outside roster
	if v.Lines[0].BlankRest || !v.Lines[5].BlankRest || !v.Lines[7].BlankRest || len(v.Raw) != 7 {
		t.Fatal("unexpected rest-day rows")
	}
	src.Rows = append(src.Rows, punch{"F", "F", sat.Add(10 * time.Hour)})
	v = check(7, 1, 21, 0)
	if v.Lines[6].BlankRest || !v.Lines[7].BlankRest {
		t.Fatal("only Saturday should be a workday")
	}
	st.Config.Rest = []string{date(sat)}
	check(0, 0, 0, 7)
	st.Config.Rest = nil
	st.Config.Include = []string{"A", "B", "C", "D", "E", "G"}
	check(0, 0, 0, 6)
	st.Config.RestThreshold = 4
	check(6, 1, 18, 0)
	st.Config.RestThreshold = 10
	st.Config.Work = []string{date(sat)}
	check(6, 1, 18, 0)
	st.Edits[date(sat)+"|G"] = edit{Day: "rest"}
	st.Edits[date(s.end)+"|A"] = edit{Day: "work"}
	v = check(6, 1, 18, 0)
	if v.Lines[5].Work || !v.Lines[6].Work || v.Lines[6].BlankRest {
		t.Fatal("personal override lost")
	}
}

func TestOnlySelectedNames(t *testing.T) {
	sat := tm("2026-12-12")
	src := source{Staff: map[string]string{"1": "同名", "2": "同名", "3": "另一人"}}
	src.Rows = []punch{{"1", "同名", sat.Add(10 * time.Hour)}, {"2", "同名", sat.Add(11 * time.Hour)}}
	st := state{Config: defaults()}
	st.Config.RestThreshold = 1
	v, err := calculate(span{sat, sat, "补打"}, src, st)
	if err != nil {
		t.Fatal(err)
	}
	sub, err := v.forNames([]string{"2", "3"})
	if err != nil || len(sub.Lines) != 2 || len(sub.People) != 2 || len(sub.Raw) != 1 || sub.Raw[0].UID != "2" {
		t.Fatal(sub, err)
	}
	if sub.Total.Days != 2 || sub.Total.Absent != 1 || sub.Total.Missing != 7 || sub.Total.Late != 1 || sub.Roster["1"] != "" {
		t.Fatal("selection changed the schedule or included another employee", sub)
	}
	if v.Total.Days != 3 || len(v.Raw) != 2 || len(v.Lines) != 3 {
		t.Fatal("changed full report")
	}
	for _, invalid := range [][]string{{}, {"3", "unknown"}} {
		if _, err := v.forNames(invalid); err == nil {
			t.Fatal("invalid selection accepted")
		}
	}
}
