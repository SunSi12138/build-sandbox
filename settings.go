package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"
)

type rule struct{ Start, Plan, End string }
type config struct {
	Setup   preferences
	Rules   [4]rule
	Days    [7]bool // Mon first
	Include []string

	Rest, Work    []string // exceptions
	RestThreshold int      // strictly more distinct staff makes a scheduled day off a workday
}

func defaults() config {
	return config{Setup: initialPrefs(), RestThreshold: 5, Rules: [4]rule{{"09:00", "10:00", "11:00"}, {"12:00", "13:00", "14:00"}, {"14:30", "15:30", "16:30"}, {"17:30", "18:30", "19:30"}}, Days: [7]bool{true, true, true, true, true, false, false}}
}
func clock(s string) int { t, _ := time.Parse("15:04", s); return 60*t.Hour() + t.Minute() }
func (c config) validate() error {
	if e := c.Setup.validate(); e != nil {
		return e
	}
	if c.RestThreshold < 0 || c.RestThreshold > 250000 {
		return errors.New("休息日打卡人数门槛应在 0 到 250000 之间")
	}
	last := ""
	for i, r := range c.Rules {
		for _, s := range []string{r.Start, r.Plan, r.End} {
			if v, e := time.Parse("15:04", s); e != nil || v.Format("15:04") != s {
				return errors.New("时间请按 HH:MM 填写")
			}
		}
		if r.Start <= last || r.Start > r.Plan || r.Plan > r.End {
			return fmt.Errorf("第 %d 个时段有误。时段不能重叠，标准时间必须落在有效区间内", i+1)
		}
		last = r.End
	}
	seen := map[string]bool{}
	for _, s := range append(append([]string{}, c.Rest...), c.Work...) {
		if _, e := parse(s); e != nil || seen[s] {
			return errors.New("休息日和调班日请逐个填写不重复的 YYYY-MM-DD 日期")
		}
		seen[s] = true
	}
	if c.Include != nil && len(c.Include) == 0 {
		return errors.New("请至少选择一人")
	}
	for _, s := range c.Include {
		if len(s) > 300 || strings.TrimSpace(s) == "" {
			return errors.New("请检查员工名单")
		}
	}
	return nil
}

type edit struct {
	Slots         *[4]string // nil keeps automatic choices
	Reason, Extra string
	Day           string // work or rest
}
type state struct {
	Config   config
	Edits    map[string]edit
	Revision int64
}

func load(out string) (state, error) {
	a := state{Config: defaults(), Edits: map[string]edit{}}
	b, e := os.ReadFile(filepath.Join(out, ".attendance.json"))
	if os.IsNotExist(e) {
		return a, nil
	}
	if e != nil {
		return a, e
	}
	if e = json.Unmarshal(b, &a); e != nil {
		return a, e
	}
	if a.Edits == nil {
		a.Edits = map[string]edit{}
	}
	// Older builds kept two independent notes. Preserve both on upgrade.
	for key, v := range a.Edits {
		if v.Extra != "" {
			if v.Reason != "" {
				v.Reason += "，"
			}
			v.Reason += v.Extra
			v.Extra = ""
			a.Edits[key] = v
		}
	}
	return a, a.Config.validate()
}
func save(out string, a *state) error {
	if e := a.Config.validate(); e != nil {
		return e
	}
	a.Revision++
	return publish(filepath.Join(out, ".attendance.json"), true, func(f *os.File) error { return json.NewEncoder(f).Encode(a) })
}
