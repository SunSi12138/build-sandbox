package main

import (
	"errors"
	"fmt"
	"net"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

type preferences struct {
	Server, Share, Path, Local, Output, Unit, Title string
	Guest, Wake                                     bool
	WakeMinutes                                     int
	Job                                             job
}
type job struct {
	Enabled           bool
	Cycle             string
	Weekday, Monthday int
	At, What          string
}

func initialPrefs() preferences {
	home, _ := os.UserHomeDir()
	_, ge := os.Stat(filepath.Join(home, ".config", "weekly-attendance", "guest"))
	return preferences{WakeMinutes: 5, Path: "app.db", Guest: ge == nil, Output: filepath.Join(home, "考勤周报"), Title: "考勤", Job: job{true, "week", 1, 1, "08:00", "list"}}
}
func (p preferences) validate() error {
	if !filepath.IsAbs(p.Output) || strings.TrimSpace(p.Title) == "" {
		return errors.New("请指定完整导出目录和打印标题")
	}
	if p.Local != "" {
		if !filepath.IsAbs(p.Local) {
			return errors.New("请选择完整的本地数据库路径")
		}
	} else if p.Server != "" || p.Share != "" {
		host, port, e := net.SplitHostPort(p.Server)
		n, err := strconv.Atoi(port)
		if e != nil || host == "" || err != nil || n < 1 || n > 65535 {
			return errors.New("SMB 地址请填写主机名或 IP 和端口，例如 files.example.org:445")
		}
		if p.Share == "" || strings.ContainsAny(p.Share, "/\\") || p.Path == "" || strings.HasPrefix(p.Path, "/") {
			return errors.New("请分开填写共享名和共享内的相对文件路径")
		}
		for _, v := range strings.Split(strings.ReplaceAll(p.Path, "\\", "/"), "/") {
			if v == "" || v == ".." || v == "." {
				return errors.New("共享内路径不能含空目录、. 或 ..")
			}
		}
	}
	if p.Wake && (p.WakeMinutes < 1 || p.WakeMinutes > 60) {
		return errors.New("开机提前时间应为 1 到 60 分钟")
	}
	j := p.Job
	t, e := time.Parse("15:04", j.At)
	if e != nil || t.Format("15:04") != j.At || j.Weekday < 1 || j.Weekday > 7 || j.Monthday < 1 || j.Monthday > 31 {
		return errors.New("请检查定时时间、星期和日期")
	}
	if j.Cycle != "day" && j.Cycle != "week" && j.Cycle != "month" {
		return errors.New("请选择定时周期")
	}
	if j.What != "list" && j.What != "stats" && j.What != "both" {
		return errors.New("请选择导出内容")
	}
	return nil
}
func (o options) configDir() string {
	if o.profile != "" {
		return o.profile
	}
	return o.out
}
func (o *options) apply(p preferences) {
	o.addr = p.Server
	o.share = p.Share
	o.path = p.Path
	o.local = p.Local
	o.out = p.Output
	o.guest = p.Guest
	o.job = p.Job
}
func (o options) effective(p preferences) preferences {
	p.Server = o.addr
	p.Share = o.share
	p.Path = o.path
	p.Local = o.local
	p.Output = o.out
	p.Guest = o.guest
	return p
}
func checkOutput(dir string) error {
	if e := os.MkdirAll(dir, 0700); e != nil {
		return e
	}
	f, e := os.CreateTemp(dir, ".check-*")
	if e != nil {
		return e
	}
	f.Close()
	defer os.Remove(f.Name())
	if e = os.Link(f.Name(), f.Name()+".ok"); e != nil {
		return fmt.Errorf("请选择支持原子写入的本地目录：%w", e)
	}
	return os.Remove(f.Name() + ".ok")
}
func calendarMonth(t time.Time) time.Time { return time.Date(t.Year(), t.Month(), 1, 0, 0, 0, 0, zone) }
func (j job) occurrence(t time.Time, offset int) time.Time {
	a := day(t)
	switch j.Cycle {
	case "day":
		a = plus(a, offset)
	case "week":
		a = plus(monday(a), j.Weekday-1+offset*7)
	case "month":
		first := calendarMonth(a).AddDate(0, offset, 0)
		a = plus(first, min(j.Monthday, plus(first.AddDate(0, 1, 0), -1).Day())-1)
	}
	return a.Add(time.Duration(clock(j.At)) * time.Minute)
}
func (j job) next(now time.Time) time.Time {
	t := j.occurrence(now, 0)
	if !t.After(now) {
		return j.occurrence(now, 1)
	}
	return t
}
func (j job) period(t time.Time) span {
	a := day(t)
	switch j.Cycle {
	case "day":
		return span{plus(a, -1), plus(a, -1), "日报"}
	case "month":
		m := calendarMonth(a)
		return span{m.AddDate(0, -1, 0), plus(m, -1), "月报"}
	default:
		m := monday(a)
		return span{plus(m, -7), plus(m, -1), "周报"}
	}
}

// Keep the wake option separate from the export cursor, even when the lead
// time crosses midnight. After wake, arm the next cycle only once.
func (p preferences) nextWake(now time.Time) int64 {
	if !p.Wake || !p.Job.Enabled {
		return 0
	}
	lead := time.Duration(p.WakeMinutes) * time.Minute
	return p.Job.next(now.Add(lead)).Add(-lead).Unix()
}
