package main

import (
	"errors"
	"flag"
	"fmt"
	"log"
	"os"
	"path/filepath"
	"regexp"
	"syscall"
	"time"
	_ "time/tzdata"
)

const layout = "2006-01-02"

var zone = func() *time.Location {
	l, e := time.LoadLocation("Asia/Shanghai")
	if e != nil {
		panic(e)
	}
	return l
}()

type options struct {
	profile                                       string
	job                                           job
	due                                           []span
	stats                                         bool
	addr, share, path, local, out, week, from, to string
	manual, force, plan, auto, guest              bool
}
type span struct {
	start, end time.Time
	kind       string
}                             // inclusive calendar dates
func date(t time.Time) string { return t.Format(layout) }
func day(t time.Time) time.Time {
	y, m, d := t.In(zone).Date()
	return time.Date(y, m, d, 0, 0, 0, 0, zone)
}
func plus(t time.Time, n int) time.Time { return t.AddDate(0, 0, n) }
func monday(t time.Time) time.Time      { return plus(day(t), -(int(t.In(zone).Weekday())+6)%7) }
func parse(s string) (time.Time, error) { return time.ParseInLocation(layout, s, zone) }
func (s span) name() string {
	return "考勤" + s.kind + "_" + date(s.start) + "_" + date(s.end) + ".pdf"
}

var pattern = regexp.MustCompile(`^考勤(周报|补打|日报|月报)_([0-9]{4}-[0-9]{2}-[0-9]{2})_([0-9]{4}-[0-9]{2}-[0-9]{2})\.pdf$`)

func history(out string, today time.Time) (time.Time, map[string]bool, error) {
	files, e := os.ReadDir(out)
	if e != nil {
		return time.Time{}, nil, e
	}
	var last time.Time
	valid := map[string]bool{}
	for _, f := range files {
		m := pattern.FindStringSubmatch(f.Name())
		if m == nil || !f.Type().IsRegular() {
			continue
		}
		a, x := parse(m[2])
		b, y := parse(m[3])
		if x != nil || y != nil || a.After(b) || !b.Before(today) {
			continue
		}
		if m[1] == "周报" && (a.Weekday() != time.Monday || !plus(a, 6).Equal(b)) {
			continue
		}
		if !validPDF(filepath.Join(out, f.Name())) {
			continue
		}
		valid[f.Name()] = true
		if b.After(last) {
			last = b
		}
	}
	return last, valid, nil
}
func plan(o options, now time.Time) ([]span, error) {
	today := day(now)
	yesterday := plus(today, -1)
	prev := plus(monday(today), -7)
	if o.auto && (o.week != "" || o.manual || o.force || o.from != "" || o.to != "") {
		return nil, errors.New("自动任务不能和手动选项混用")
	}
	if o.stats && o.week == "" && o.from == "" && o.to == "" && !o.manual {
		o.week = date(prev)
	}
	if o.week != "" {
		if o.manual || o.from != "" || o.to != "" {
			return nil, errors.New("请只选择一种日期模式")
		}
		t, e := parse(o.week)
		if e != nil {
			return nil, e
		}
		w := monday(t)
		if w.After(prev) {
			return nil, errors.New("请选择已经结束的一周")
		}
		return []span{{w, plus(w, 6), "周报"}}, nil
	}
	last, valid, e := history(o.out, today)
	if e != nil {
		return nil, e
	}
	if o.manual || o.from != "" || o.to != "" {
		a, b := plus(today, -7), yesterday
		if !last.IsZero() {
			a = plus(last, 1)
		}
		if o.from != "" {
			a, e = parse(o.from)
			if e != nil {
				return nil, e
			}
		}
		if o.to != "" {
			b, e = parse(o.to)
			if e != nil {
				return nil, e
			}
		}
		if a.Year() < 2000 {
			return nil, errors.New("起始日期须在 2000 年后")
		}
		if !b.Before(today) {
			return nil, errors.New("结束日期最晚为昨天")
		}
		if a.After(b) {
			if o.from != "" || o.to != "" {
				return nil, errors.New("开始日期晚于结束日期")
			}
			return nil, nil
		}
		return []span{{a, b, "补打"}}, nil
	}
	// Pin the first scheduled week even if the first SMB read fails.
	marker := filepath.Join(o.out, ".first-monday")
	start := prev
	data, err := os.ReadFile(marker)
	if err == nil {
		start, e = parse(string(data))
		if e != nil || start.Weekday() != time.Monday || start.After(prev) {
			return nil, errors.New("请检查系统时钟和 .first-monday")
		}
	} else if !os.IsNotExist(err) {
		return nil, err
	} else if !o.plan {
		if e = publish(marker, false, func(f *os.File) error { _, err := f.WriteString(date(start)); return err }); e != nil {
			return nil, e
		}
	}
	var result []span
	for a := start; !a.After(prev); a = plus(a, 7) {
		s := span{a, plus(a, 6), "周报"}
		if !valid[s.name()] || o.force && a.Equal(prev) {
			result = append(result, s)
		}
	}
	return result, nil
}
func publish(path string, replace bool, write func(*os.File) error) error {
	f, e := os.CreateTemp(filepath.Dir(path), ".writing-*")
	if e != nil {
		return e
	}
	defer os.Remove(f.Name())
	e = write(f)
	if e == nil {
		e = f.Sync()
	}
	ce := f.Close()
	if e != nil {
		return e
	}
	if ce != nil {
		return ce
	}
	if replace {
		return os.Rename(f.Name(), path)
	}
	return os.Link(f.Name(), path)
}
func run(o options, now time.Time) error {
	if e := os.MkdirAll(o.out, 0700); e != nil {
		return e
	}
	dir, e := os.Open(o.out)
	if e != nil {
		return e
	}
	defer dir.Close()
	if !o.auto || filepath.Clean(o.profile) != filepath.Clean(o.out) {
		if e = syscall.Flock(int(dir.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); e != nil {
			return fmt.Errorf("输出目录无法加锁，可能已有任务运行：%w", e)
		}
	}
	var spans []span
	if o.auto {
		for _, s := range o.due {
			if !validPDF(filepath.Join(o.out, s.name())) {
				spans = append(spans, s)
			}
		}
	} else {
		spans, e = plan(o, now)
		if e != nil {
			return e
		}
		if o.stats {
			for i := range spans {
				spans[i].kind = "统计"
			}
		}
	}
	if len(spans) == 0 {
		if o.plan {
			return nil
		}
		fmt.Println("已是最新，无需导出。")
		return nil
	}
	if o.plan {
		for _, s := range spans {
			fmt.Println(date(s.start), date(s.end))
		}
		return nil
	}
	for _, s := range spans {
		p := filepath.Join(o.out, s.name())
		if _, err := os.Lstat(p); err == nil && !o.force {
			return fmt.Errorf("文件已存在，未覆盖，请先检查或移走：%s", p)
		} else if err != nil && !os.IsNotExist(err) {
			return err
		}
	}
	db, clean, e := snapshot(o)
	if e != nil {
		return e
	}
	defer clean()
	for _, s := range spans {
		src, e := fetch(db, s)
		if e != nil {
			return e
		}
		p := filepath.Join(o.out, s.name())
		st, err := load(o.configDir())
		if err != nil {
			return err
		}
		rep, err := calculate(s, src, st)
		if err != nil {
			return err
		}
		if e = publish(p, o.force, func(f *os.File) error { return export(f, s, rep, st.Config) }); e != nil {
			return e
		}
		fmt.Printf("已导出 %d 条打卡记录：%s\n", len(rep.Raw), p)
	}
	return nil
}
func main() {
	syscall.Umask(0077)
	home, _ := os.UserHomeDir()
	var o options
	desktopMode := flag.Bool("desktop", false, "供 Qt 界面使用的本地输入输出模式")
	p := initialPrefs()
	flag.StringVar(&o.profile, "profile", filepath.Join(home, ".config", "weekly-attendance"), "本地设置目录")
	wake := flag.Bool("next-wake", false, "输出下次开机时间")
	flag.BoolVar(&o.stats, "stats", false, "仅导出考勤统计")
	flag.BoolVar(&o.guest, "guest", p.Guest, "Guest 访客共享")
	flag.StringVar(&o.addr, "server", p.Server, "SMB 地址")
	flag.StringVar(&o.share, "share", p.Share, "共享名")
	flag.StringVar(&o.path, "path", p.Path, "共享内路径")
	flag.StringVar(&o.out, "out", p.Output, "报表目录")
	flag.StringVar(&o.local, "db", "", "改用本地 SQLite 文件")
	flag.BoolVar(&o.manual, "manual", false, "上次报表结束次日到昨天，无历史取最近七天")
	flag.StringVar(&o.week, "week", "", "选择已结束周内任一天 YYYY-MM-DD")
	flag.StringVar(&o.from, "from", "", "补打开始日 YYYY-MM-DD")
	flag.StringVar(&o.to, "to", "", "补打结束日，默认昨天")
	flag.BoolVar(&o.plan, "plan", false, "只显示计划日期")
	flag.BoolVar(&o.force, "force", false, "替换本次指定的同名报表")
	flag.BoolVar(&o.auto, "auto", false, "按用户设置运行已到期的任务")
	flag.Parse()
	if flag.NArg() != 0 || home == "" && o.out == "考勤周报" {
		log.Fatal("请检查参数或指定 -out")
	}
	if e := os.MkdirAll(o.profile, 0700); e != nil {
		log.Fatal(e)
	}
	if _, e := os.Stat(filepath.Join(o.profile, ".attendance.json")); os.IsNotExist(e) && o.profile != p.Output {
		if _, e = os.Stat(filepath.Join(p.Output, ".attendance.json")); e == nil {
			old, err := load(p.Output)
			if err != nil {
				log.Fatal(err)
			}
			if err = save(o.profile, &old); err != nil {
				log.Fatal(err)
			}
		}
	}
	if o.auto {
		dir, err := os.Open(o.profile)
		if err != nil {
			log.Fatal(err)
		}
		defer dir.Close()
		if err = syscall.Flock(int(dir.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
			log.Fatal("正在保存设置或导出，稍后重试")
		}
	}
	st, err := load(o.profile)
	if err != nil {
		log.Fatal(err)
	}
	prefs := st.Config.Setup
	overrides := o.effective(prefs)
	o.apply(prefs)
	flag.Visit(func(f *flag.Flag) {
		switch f.Name {
		case "server":
			o.addr = overrides.Server
		case "share":
			o.share = overrides.Share
		case "path":
			o.path = overrides.Path
		case "guest":
			o.guest = overrides.Guest
		case "db":
			o.local = overrides.Local
		case "out":
			o.out = overrides.Output
		}
	})
	if *wake {
		if !o.job.Enabled {
			fmt.Println(0)
			return
		}
		now := time.Now()
		when := o.job.next(now).Add(-5 * time.Minute)
		if !when.After(now) {
			when = now.Add(time.Minute)
		}
		fmt.Println(when.Unix())
		return
	}
	if o.auto {
		if o.stats || o.plan || o.manual || o.force || o.from != "" || o.to != "" || o.week != "" || *desktopMode {
			log.Fatal("自动任务不能和手动选项混用")
		}
		if err := scheduled(o, time.Now()); err != nil {
			log.Fatal(err)
		}
		return
	}
	if *desktopMode {
		if err := serve(o); err != nil {
			log.Fatal(err)
		}
		return
	}
	if err := run(o, time.Now()); err != nil {
		log.Fatal(err)
	}
}
