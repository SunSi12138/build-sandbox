package main

import (
	"errors"
	"fmt"
	"slices"
	"strings"
	"time"
)

type source struct {
	Rows  []punch
	Staff map[string]string
	Info  string
}
type entry struct {
	Key, Date, Week, Name                           string
	Work, BlankRest                                 bool
	Times                                           []string
	Slots                                           [4]string
	Edit                                            edit
	Missing, Late, Early, LateMin, EarlyMin, Unused int
	Status                                          string
	Other                                           []string
}
type stat struct {
	UID, Name                                                                          string
	Days, Full, Absent, Missing, Late, Early, LateMin, EarlyMin, Unused, Count, Filled int
}
type report struct {
	Raw    []punch `json:"-"`
	Roster map[string]string
	Lines  []entry
	People []stat
	Total  stat
	Info   string
}

func (p *stat) add(r entry) {
	if r.Work {
		p.Days++
		p.Filled += 4 - r.Missing
		if r.Missing == 0 {
			p.Full++
		}
		if len(r.Times) == 0 {
			p.Absent++
		}
	}
	p.Count += len(r.Times)
	p.Missing += r.Missing
	p.Late += r.Late
	p.Early += r.Early
	p.LateMin += r.LateMin
	p.EarlyMin += r.EarlyMin
	p.Unused += r.Unused
}
func (d *entry) assign(c config) error {
	if d.Edit.Slots != nil && d.Work {
		d.Slots = *d.Edit.Slots
	} else {
		for _, t := range d.Times {
			m := t[:5]
			if d.Work {
				for i, r := range c.Rules {
					if m >= r.Start && m <= r.End && (d.Slots[i] == "" || i%2 == 1) {
						d.Slots[i] = t
					}
				}
			}

		}
	}
	used := map[string]bool{}
	last := ""
	issues := []string{}
	for i, t := range d.Slots {
		if t == "" {
			if d.Work {
				d.Missing++
			}
			continue
		}
		if !slices.Contains(d.Times, t) || used[t] || t <= last {
			return fmt.Errorf("%s %s 的选卡无效，请按先后顺序选择当天不同的原始记录", d.Date, d.Name)
		}

		used[t] = true
		last = t
		if i < 4 {
			diff := clock(t[:5]) - clock(c.Rules[i].Plan)
			if i%2 == 0 && diff > 0 {
				d.Late++
				d.LateMin += diff
			}
			if i%2 == 1 && diff < 0 {
				d.Early++
				d.EarlyMin -= diff
			}
		}
	}
	if d.Missing > 0 {
		issues = append(issues, fmt.Sprintf("缺%d卡", d.Missing))
	}
	if d.Late > 0 {
		issues = append(issues, fmt.Sprintf("迟到%d分", d.LateMin))
	}
	if d.Early > 0 {
		issues = append(issues, fmt.Sprintf("早退%d分", d.EarlyMin))
	}
	for _, t := range d.Times {
		if used[t] {
			delete(used, t)
		} else {
			d.Other = append(d.Other, t)
		}
	}
	d.Unused = len(d.Other)
	if len(issues) == 0 {
		if d.Work {
			issues = append(issues, "正常")
		} else if len(d.Times) > 0 {
			issues = append(issues, "休息日打卡")
		} else {
			issues = append(issues, "休息")
		}
	}
	d.Status = strings.Join(issues, " · ")
	return nil
}
func calculate(s span, src source, st state) (report, error) {
	c := st.Config
	result := report{Info: src.Info, Lines: []entry{}, People: []stat{}}
	if e := c.validate(); e != nil {
		return result, e
	}
	result.Roster = src.Staff
	by := map[string][]string{}
	turnout := map[string]int{}
	selected := map[string]bool{}
	for _, uid := range c.Include {
		selected[uid] = true
	}
	for _, p := range src.Rows {
		if c.Include != nil && (!selected[p.UID] || src.Staff[p.UID] == "") {
			continue
		}
		result.Raw = append(result.Raw, p)
		day := date(p.At)
		k := day + "|" + p.UID
		// Allow unlisted punches in raw exports, never in the headcount.
		if _, listed := src.Staff[p.UID]; listed && len(by[k]) == 0 {
			turnout[day]++
		}
		by[k] = append(by[k], p.At.Format("15:04:05.000"))
	}
	list := []string{}
	for uid := range src.Staff {
		if c.Include == nil || selected[uid] {
			list = append(list, uid)
		}
	}
	slices.SortFunc(list, func(i, j string) int {
		if src.Staff[i] == src.Staff[j] {
			return strings.Compare(i, j)
		}
		return strings.Compare(src.Staff[i], src.Staff[j])
	})
	if c.Include != nil {
		result.Info = fmt.Sprintf("仅导出所选 %d 人，原始明细同步筛选。", len(list))
		if len(list) == 0 {
			return result, errors.New("所选编号均已不在设备名单中，请更新导出人员")
		}
	} else {
		result.Info += fmt.Sprintf(" 当前统计 %d 人。", len(list))
	}
	if (int(s.end.Sub(s.start)/(24*time.Hour))+1)*len(list) > 250000 {
		return result, errors.New("汇总超过 25 万人日，请分段导出")
	}
	// Decide once per date, including staff without punches in a makeup workday.
	workdays := map[string]bool{}
	for t := s.start; !t.After(s.end); t = plus(t, 1) {
		day := date(t)
		workdays[day] = c.Days[(int(t.Weekday())+6)%7] || turnout[day] > c.RestThreshold
	}
	for _, day := range c.Rest {
		workdays[day] = false
	}
	for _, day := range c.Work {
		workdays[day] = true
	}
	for _, uid := range list {
		n := src.Staff[uid]
		p := stat{UID: uid, Name: n}
		for t := s.start; !t.After(s.end); t = plus(t, 1) {
			day := date(t)
			key := day + "|" + uid
			r := entry{Key: key, Name: n, Date: day, Week: weekday(t), Times: by[key], Edit: st.Edits[key]}
			r.Work = workdays[day]
			if r.Edit.Day != "" {
				r.Work = r.Edit.Day == "work"
			}
			// Keep blank rows available for personal overrides in the desktop.
			r.BlankRest = !workdays[day] && !r.Work && len(r.Times) == 0
			if e := r.assign(c); e != nil {
				return result, e
			}
			result.Lines = append(result.Lines, r)
			p.add(r)
			result.Total.add(r)
		}
		result.People = append(result.People, p)
	}
	slices.SortStableFunc(result.Lines, func(a, b entry) int { return strings.Compare(a.Date, b.Date) })
	return result, nil
}

// Filter after scheduling so a one-person printout retains the group's workdays.
func (r report) forNames(ids []string) (report, error) {
	keep := make(map[string]bool, len(ids))
	for _, id := range ids {
		keep[id] = true
	}
	out := report{Roster: make(map[string]string, len(keep))}
	for _, p := range r.People {
		if keep[p.UID] {
			out.People = append(out.People, p)
			out.Roster[p.UID] = p.Name
		}
	}
	if len(out.People) == 0 || len(out.People) != len(keep) {
		return report{}, errors.New("请在姓名表头重新选择要导出的人员")
	}
	for _, row := range r.Lines {
		_, id, ok := strings.Cut(row.Key, "|")
		if ok && keep[id] {
			out.Lines = append(out.Lines, row)
			out.Total.add(row)
		}
	}
	for _, p := range r.Raw {
		if keep[p.UID] {
			out.Raw = append(out.Raw, p)
		}
	}
	return out, nil
}
