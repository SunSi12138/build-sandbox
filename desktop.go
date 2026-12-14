package main

import (
	"bufio"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"syscall"
	"time"
)

// Private stdin/stdout channel to the local Qt process, no network listener.
type request struct {
	Only                    []string
	Warm, Refresh           bool
	Action, Start, End, Key string
	Config                  config
	Edit                    edit
	Revision                int64
}
type reply struct {
	NoteAck                                                                  bool
	Synced, SyncError                                                        string
	Syncing, Polling                                                         bool
	Next, Notice                                                             string
	Staff                                                                    map[string]string
	Error, Path, Start, End, WeekStart, WeekEnd, ManualStart, Yesterday, Out string
	Report                                                                   *report
	Config                                                                   config
	Revision                                                                 int64
}
type desktop struct {
	cache    *sessionCache
	viewCopy *localCopy
	opts     options
	period   span
	data     *source
}

func (d *desktop) handle(q request) (reply, error) {
	if d.cache == nil {
		d.cache = &sessionCache{}
	}
	candidate := *d
	original := d
	d = &candidate
	today := day(time.Now())
	o := d.opts
	out := reply{Out: o.out, Yesterday: date(plus(today, -1)), WeekStart: date(plus(monday(today), -7)), WeekEnd: date(plus(monday(today), -1))}
	if q.Action == "syncstate" {
		out.Polling = true
		d.stateOfSync(&out)
		return out, nil
	}
	if q.Action == "test" {
		if err := q.Config.Setup.validate(); err != nil {
			return out, err
		}
		o.apply(q.Config.Setup)
		var v *localCopy
		var err error
		if endpoint(o) == endpoint(d.opts) {
			v, err = d.cache.read(o, true)
		} else {
			v, err = download(o)
			if err == nil {
				d.cache.tested = v
			}
		}
		if err != nil {
			return out, err
		}
		out.Notice = fmt.Sprintf("已同步 %d 人，保存后可直接读取。", len(v.src.Staff))
		return out, nil
	}
	if q.Action == "roster" {
		v, e := d.cache.read(o, false)
		if e != nil {
			return out, e
		}
		out.Staff = v.src.Staff
		if d.data != nil && d.viewCopy != v {
			data := v.forPeriod(d.period)
			d.data = &data
			d.viewCopy = v
		}
	}
	if q.Action == "preview" {
		a, e := parse(q.Start)
		if e != nil {
			return out, e
		}
		b, e := parse(q.End)
		if e != nil {
			return out, e
		}
		if a.After(b) || !b.Before(today) || a.Year() < 2000 || plus(a, 365).Before(b) {
			return out, errors.New("选择最多 366 天，结束日期不能晚于昨天")
		}
		s := span{a, b, "补打"}
		if a.Weekday() == time.Monday && plus(a, 6).Equal(b) {
			s.kind = "周报"
		}
		v, e := d.cache.read(o, q.Refresh)
		if e != nil {
			return out, e
		}
		data := v.forPeriod(s)
		d.viewCopy = v
		d.period = s
		d.data = &data
	}
	dir, e := os.Open(o.configDir())
	if e != nil {
		return out, e
	}
	defer dir.Close()
	if e = syscall.Flock(int(dir.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); e != nil {
		return out, errors.New("正在自动导出，请稍后重试")
	}
	st, e := load(o.configDir())
	if e != nil {
		return out, e
	}
	write := false
	oldJob := st.Config.Setup.Job
	st.Config.Setup = o.effective(st.Config.Setup)
	if q.Action != "init" && q.Action != "preview" && st.Revision != q.Revision {
		return out, errors.New("其他窗口已保存新设置，请重新读取数据或重启窗口")
	}
	switch q.Action {
	case "init", "preview", "roster":
	case "settings":
		p := q.Config.Setup
		if e := p.validate(); e != nil {
			return out, e
		}
		if e := checkOutput(p.Output); e != nil {
			return out, e
		}
		if o.addr != p.Server || o.share != p.Share || o.path != p.Path || o.local != p.Local || o.guest != p.Guest {
			d.data = nil
			d.viewCopy = nil
		}
		o.apply(p)
		d.opts = o
		st.Config.Setup = p
		out.Out = p.Output
		write = true
	case "config":
		q.Config.Setup = st.Config.Setup
		if e = q.Config.validate(); e != nil {
			return out, e
		}
		st.Config = q.Config
		write = true
	case "remark":
		datePart, id, ok := strings.Cut(q.Key, "|")
		if d.data == nil || !ok || d.data.Staff[id] == "" || len(q.Edit.Reason) > 4096 {
			return out, errors.New("请检查备注长度和员工编号")
		}
		stamp, err := parse(datePart)
		if err != nil || stamp.Before(d.period.start) || stamp.After(d.period.end) {
			return out, errors.New("备注日期不属于当前预览")
		}
		current := st.Edits[q.Key]
		current.Reason = q.Edit.Reason
		if current.Reason == "" && current.Day == "" && current.Slots == nil && current.Extra == "" {
			delete(st.Edits, q.Key)
		} else {
			st.Edits[q.Key] = current
		}
		if err = save(o.configDir(), &st); err != nil {
			return out, err
		}
		out.Revision = st.Revision
		return out, nil
	case "edit":
		if d.data == nil || len(q.Key) < 12 || len(q.Edit.Reason) > 4096 || len(q.Edit.Extra) > 1500 {
			return out, errors.New("请重新读取或缩短备注文字")
		}
		if q.Edit.Day != "" && q.Edit.Day != "work" && q.Edit.Day != "rest" {
			return out, errors.New("出勤设置不正确")
		}
		st.Edits[q.Key] = q.Edit
		write = true
	case "export", "stats", "raw":
		if d.data == nil {
			return out, errors.New("请先读取打卡数据")
		}
	default:
		return out, errors.New("无效操作")
	}
	if d.data != nil {
		s := d.period
		rep, e := calculate(s, *d.data, st)
		if e != nil {
			return out, e
		}
		out.Report = &rep
		out.Start = date(s.start)
		out.End = date(s.end)
		if q.Action == "export" || q.Action == "stats" || q.Action == "raw" {
			if q.Action == "stats" {
				s.kind = "统计"
			} else if q.Action == "raw" {
				s.kind = "明细"
			}
			if e := os.MkdirAll(o.out, 0700); e != nil {
				return out, e
			}
			printReport := rep
			name := s.name()
			if q.Only != nil {
				filtered, err := rep.forNames(q.Only)
				if err != nil {
					return out, err
				}
				printReport = filtered
				// A partial report must never advance full-roster catch-up history.
				name = strings.TrimSuffix(name, ".pdf") + fmt.Sprintf("_筛选%d人.pdf", len(printReport.People))
			}
			target := filepath.Join(o.out, name)
			if _, e = os.Lstat(target); e == nil {
				target = filepath.Join(o.out, strings.TrimSuffix(name, ".pdf")+"_复核_"+time.Now().In(zone).Format("20060102_150405.000")+".pdf")
			}
			e = publish(target, false, func(f *os.File) error { return export(f, s, printReport, st.Config) })
			if e != nil {
				return out, e
			}
			out.Path = target
		}
	}
	if write {
		if oldJob != st.Config.Setup.Job {
			j := st.Config.Setup.Job
			if e := checkpoint(o.configDir(), cursor{j, j.next(time.Now())}); e != nil {
				return out, e
			}
		}
		if e = save(o.configDir(), &st); e != nil {
			return out, e
		}
	}
	out.Revision = st.Revision
	out.Config = st.Config
	if st.Config.Setup.Job.Enabled {
		out.Next = st.Config.Setup.Job.next(time.Now()).Format("2006-01-02 15:04")
	}
	last, _, e := history(o.out, today)
	if e != nil && !os.IsNotExist(e) {
		out.Notice = "导出目录不可用，请在设置中重新选择。"
	}
	if last.IsZero() {
		out.ManualStart = date(plus(today, -7))
	} else if plus(last, 1).Before(today) {
		out.ManualStart = date(plus(last, 1))
	}
	if q.Action == "settings" {
		d.cache.switchTo(o)
		if d.data != nil && d.cache.current != nil && d.viewCopy != d.cache.current {
			d.data = nil
			d.viewCopy = nil
			out.Report = nil
		}
	}
	if q.Warm && (o.local != "" || o.addr != "") && (q.Action == "init" || q.Action == "settings") && d.data == nil {
		d.cache.warm(o)
	}
	d.stateOfSync(&out)
	*original = candidate
	return out, nil
}
func serve(o options) error {
	if e := os.MkdirAll(o.configDir(), 0700); e != nil {
		return e
	}
	d := desktop{opts: o}
	input := bufio.NewScanner(os.Stdin)
	input.Buffer(make([]byte, 4096), 2<<20)
	enc := json.NewEncoder(os.Stdout)
	for input.Scan() {
		var q request
		var resp reply
		e := json.Unmarshal(input.Bytes(), &q)
		if e == nil {
			resp, e = d.handle(q)
		}
		if e != nil {
			resp = reply{Error: fmt.Sprint(e)}
		}
		resp.NoteAck = q.Action == "remark"
		if e = enc.Encode(resp); e != nil {
			return e
		}
	}
	return input.Err()
}
