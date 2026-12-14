package main

import (
	"database/sql"
	"errors"
	smb "github.com/cloudsoda/go-smb2"
	"io"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
	"time"
)

func tm(s string) time.Time {
	v, e := parse(s)
	if e != nil {
		panic(e)
	}
	return v
}
func fake(t *testing.T, dir string, s span) {
	t.Helper()
	if e := publish(filepath.Join(dir, s.name()), false, func(f *os.File) error { return export(f, s, report{}, defaults()) }); e != nil {
		t.Fatal(e)
	}
}
func TestWeekAndHoles(t *testing.T) {
	o := options{out: t.TempDir()}
	spans, e := plan(o, tm("2026-01-05"))
	if e != nil || len(spans) != 1 || spans[0].name() != "考勤周报_2025-12-29_2026-01-04.pdf" {
		t.Fatal(spans, e)
	}
	fake(t, o.out, span{tm("2026-01-05"), tm("2026-01-11"), "周报"})
	fake(t, o.out, span{tm("2026-01-12"), tm("2026-01-18"), "补打"})
	spans, e = plan(o, tm("2026-01-26"))
	if e != nil || len(spans) != 3 || date(spans[0].start) != "2025-12-29" || date(spans[1].start) != "2026-01-12" || date(spans[2].end) != "2026-01-25" {
		t.Fatal(spans, e)
	}
	for _, s := range spans {
		fake(t, o.out, s)
	}
	if v, e := plan(o, tm("2026-01-26")); e != nil || len(v) != 0 {
		t.Fatal(v, e)
	}
}
func TestManual(t *testing.T) {
	o := options{out: t.TempDir(), manual: true}
	day := tm("2026-02-05")
	check := func(a, b string) {
		t.Helper()
		v, e := plan(o, day)
		if e != nil || len(v) != 1 || date(v[0].start) != a || date(v[0].end) != b {
			t.Fatal(v, e)
		}
	}
	os.WriteFile(filepath.Join(o.out, "考勤周报_2026-01-26_2026-02-01.pdf"), []byte("broken"), 0600)
	check("2026-01-29", "2026-02-04")
	fake(t, o.out, span{tm("2026-01-26"), tm("2026-02-02"), "补打"})
	check("2026-02-03", "2026-02-04")
	fake(t, o.out, span{tm("2026-02-03"), tm("2026-02-04"), "补打"})
	v, e := plan(o, day)
	if len(v) != 0 || e != nil {
		t.Fatal(v, e)
	}
	o.from = "2026-01-28"
	check(o.from, "2026-02-04")
	o.to = date(day)
	if _, e := plan(o, day); e == nil {
		t.Fatal("accepted today")
	}
}
func TestSidecars(t *testing.T) {
	for _, e := range []error{os.ErrNotExist, &smb.ResponseError{Code: 0xc000000f}, os.ErrPermission} {
		fn := func(s string) (io.ReadCloser, error) { return nil, e }
		if _, err := copyOne(fn, "", ""); err == nil {
			t.Fatal("missing DB accepted")
		}
		if _, err := copyOne(fn, "-wal", ""); (err == nil) == errors.Is(e, os.ErrPermission) {
			t.Fatal("sidecar", e, err)
		}
	}
}
func TestSnapshotAndBoundary(t *testing.T) {
	dir := t.TempDir()
	file := filepath.Join(dir, "app.db")
	src, e := sql.Open("sqlite3", file)
	if e != nil {
		t.Fatal(e)
	}
	defer src.Close()
	_, e = src.Exec("PRAGMA journal_mode=WAL;CREATE TABLE User(uid TEXT,name TEXT);INSERT INTO User VALUES('1','李明'); CREATE TABLE SwipeCard(name TEXT, touchTime INTEGER,faceUid TEXT);")
	if e != nil {
		t.Fatal(e)
	}
	a := tm("2026-02-02")
	b := plus(a, 7)
	for _, n := range []int64{a.UnixMilli() - 1, a.UnixMilli(), b.UnixMilli() - 1, b.UnixMilli()} {
		if _, e = src.Exec("INSERT INTO SwipeCard VALUES(?,?,'1')", "李明", n); e != nil {
			t.Fatal(e)
		}
	}
	o := options{out: dir, local: file}
	db, stop, e := snapshot(o)
	if e != nil {
		t.Fatal(e)
	}
	defer stop()
	v, e := query(db, span{a, plus(b, -1), "周报"})
	if e != nil || len(v) != 2 || !reflect.DeepEqual(v[0], punch{"1", "李明", a}) || v[1].At.UnixMilli() != b.UnixMilli()-1 {
		t.Fatal(v, e)
	}
	if e = run(o, b); e != nil {
		t.Fatal(e)
	}
	if e = run(o, b); e != nil {
		t.Fatal(e)
	}
}
func TestFailure(t *testing.T) {
	dir := t.TempDir()
	e := publish(filepath.Join(dir, "x.pdf"), false, func(f *os.File) error { io.Copy(f, strings.NewReader("partial")); return io.ErrUnexpectedEOF })
	ff, _ := os.ReadDir(dir)
	if len(ff) > 0 || e == nil {
		t.Fatal(ff, e)
	}
}
