package main

import (
	"database/sql"
	"errors"
	"fmt"
	"strings"
)

func readStaff(db *sql.DB) (source, error) {
	src := source{Staff: map[string]string{}}
	users, e := db.Query("SELECT uid, coalesce(name,'') FROM `User` WHERE uid IS NOT NULL AND trim(uid)<>''")
	if e != nil {
		return src, fmt.Errorf("读取 User 名单失败：%w", e)
	}
	counts := map[string]int{}
	for users.Next() {
		var id, name string
		if e = users.Scan(&id, &name); e != nil {
			users.Close()
			return src, e
		}
		name = strings.TrimSpace(name)
		if name == "" {
			name = "未命名"
		}
		counts[name]++
		src.Staff[id] = name
	}
	users.Close()
	if e = users.Err(); e != nil {
		return src, e
	}
	if len(src.Staff) == 0 {
		return src, errors.New("人员表为空，请检查数据库")
	}
	for id, name := range src.Staff {
		if counts[name] > 1 {
			src.Staff[id] = name + " #" + id
		}
	}
	return src, nil
}
func fetch(db *sql.DB, s span) (source, error) {
	src, e := readStaff(db)
	if e != nil {
		return src, e
	}
	src.Rows, e = query(db, s)
	if e != nil {
		return src, e
	}
	unmatched := 0
	for i, p := range src.Rows {
		if _, ok := src.Staff[p.UID]; !ok {
			unmatched++
		}
		src.Rows[i].Name = strings.TrimSpace(p.Name)
	}
	src.Info = fmt.Sprintf("设备名单 %d 人，本期名单外 %d 条只保留明细。", len(src.Staff), unmatched)
	return src, nil
}
