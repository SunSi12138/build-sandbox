package main

import (
	"database/sql"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestCopyBoundsAndSeparation(t *testing.T) {
	o := options{addr: "local:4445", share: "Store", path: "db"}
	a := tm("2026-12-13")
	b := plus(a, 1)
	v := localCopy{when: a.Add(23*time.Hour + 40*time.Minute), device: endpoint(o), src: source{Staff: map[string]string{"1": "样例"}, Rows: []punch{{"1", "样例", a.Add(-time.Millisecond)}, {"1", "样例", a}, {"1", "样例", b.Add(-time.Millisecond)}, {"1", "样例", b}}}}
	if len(v.forPeriod(span{a, a, "日报"}).Rows) != 2 {
		t.Fatal("boundary")
	}
	if !v.valid(o, b.Add(-time.Second)) || v.valid(o, b) || v.valid(o, a) {
		t.Fatal("expiry")
	}
	v.when = a
	if v.valid(o, a.Add(reuseFor)) {
		t.Fatal("stale")
	}
	o.guest = true
	if v.valid(o, a) {
		t.Fatal("guest and anonymous share cache")
	}
}
func TestCacheRefresh(t *testing.T) {
	dir := t.TempDir()
	file := filepath.Join(dir, "db")
	db, e := sql.Open("sqlite3", file)
	if e != nil {
		t.Fatal(e)
	}
	_, e = db.Exec("CREATE TABLE User(uid TEXT,name TEXT);INSERT INTO User VALUES('1','样例');CREATE TABLE SwipeCard(name TEXT, touchTime INTEGER,faceUid TEXT);INSERT INTO SwipeCard VALUES('样例',1766937600000,'1')")
	if e != nil {
		t.Fatal(e)
	}
	db.Close()
	o := options{profile: dir, out: dir, local: file}
	d := desktop{opts: o}
	cfg := defaults()
	cfg.Setup = o.effective(cfg.Setup)
	if _, e = d.handle(request{Action: "test", Config: cfg}); e != nil {
		t.Fatal(e)
	}
	if e = os.Rename(file, file+".old"); e != nil {
		t.Fatal(e)
	}
	q := request{Action: "preview", Start: "2025-12-29", End: "2026-01-04"}
	r, e := d.handle(q)
	if e != nil || r.Report.Total.Count != 1 {
		t.Fatal("cache after test", e)
	}
	q.Refresh = true
	if _, e = d.handle(q); e == nil {
		t.Fatal("force refresh reused stale copy")
	}
	if d.data == nil || len(d.data.Rows) != 1 {
		t.Fatal("lost last good data")
	}
	q.Refresh = false
	if r, e = d.handle(q); e != nil || r.SyncError == "" {
		t.Fatal("failed refresh not visible", e)
	}
	if e = os.Rename(file+".old", file); e != nil {
		t.Fatal(e)
	}
	db, e = sql.Open("sqlite3", file)
	if e != nil {
		t.Fatal(e)
	}
	if _, e = db.Exec("INSERT INTO SwipeCard VALUES('样例',1766937601000,'1')"); e != nil {
		t.Fatal(e)
	}
	db.Close()
	q.Refresh = true
	if r, e = d.handle(q); e != nil || r.Report.Total.Count != 2 || r.SyncError != "" {
		t.Fatal("new record", e)
	}
	cfg.Setup.Local = file + ".other"
	if r, e = d.handle(request{Action: "settings", Config: cfg}); e != nil || r.Report != nil || r.Synced != "" {
		t.Fatal("stale after source change", e)
	}
}

func TestRemarkOnly(t *testing.T) {
	profile := t.TempDir()
	o := options{profile: profile, out: profile, local: filepath.Join(profile, "app.db")}
	key := "2026-12-07|1"
	st := state{Config: defaults(), Edits: map[string]edit{key: {Day: "rest", Reason: "原备注", Slots: &[4]string{"10:01:00.000", "", "", ""}}}}
	if e := save(profile, &st); e != nil {
		t.Fatal(e)
	}
	d := desktop{opts: o, period: span{tm("2026-12-07"), tm("2026-12-13"), "周报"}, data: &source{Staff: map[string]string{"1": "样例"}}}
	req := request{Action: "remark", Revision: st.Revision, Key: key, Edit: edit{Reason: "临时调休"}}
	r, e := d.handle(req)
	if e != nil || r.Report != nil || r.Revision != st.Revision+1 {
		t.Fatal(e)
	}
	v, e := load(profile)
	if e != nil || v.Edits[key].Day != "rest" || v.Edits[key].Reason != "临时调休" || v.Edits[key].Slots[0] != "10:01:00.000" {
		t.Fatal("lost edits", e)
	}
	if _, e = d.handle(req); e == nil {
		t.Fatal("lost revision guard")
	}
	req.Revision = r.Revision
	for _, k := range []string{"2026-12-08|99", "2026-12-14|1", "bad"} {
		req.Key = k
		if _, e = d.handle(req); e == nil {
			t.Fatal("accepted bad key")
		}
	}
}

func TestFilteredPDFDoesNotAdvanceHistory(t *testing.T) {
	dir := t.TempDir()
	day := tm("2025-12-29")
	d := desktop{
		opts:   options{profile: dir, out: dir, local: filepath.Join(dir, "app.db")},
		period: span{day, plus(day, 6), "周报"},
		data: &source{
			Staff: map[string]string{"1": "测试甲", "2": "测试乙"},
			Rows:  []punch{{"1", "测试甲", day.Add(10 * time.Hour)}, {"2", "测试乙", day.Add(13 * time.Hour)}},
		},
	}
	for _, action := range []string{"export", "stats", "raw"} {
		reply, err := d.handle(request{Action: action, Only: []string{"2"}})
		if err != nil || !validPDF(reply.Path) || pattern.MatchString(filepath.Base(reply.Path)) {
			t.Fatal(action, reply.Path, err)
		}
		if len(reply.Report.People) != 2 || reply.Config.Include != nil {
			t.Fatal("manual export changed the roster or preview")
		}
	}
	last, _, err := history(dir, plus(day, 8))
	if err != nil || !last.IsZero() {
		t.Fatal("partial print counted as a full report", last, err)
	}
}
