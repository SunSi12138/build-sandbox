package main

import (
	"context"
	"crypto/sha256"
	"database/sql"
	"errors"
	"fmt"
	smb "github.com/cloudsoda/go-smb2"
	_ "github.com/ncruces/go-sqlite3/driver"
	_ "github.com/ncruces/go-sqlite3/embed"
	"io"
	"net"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"time"
)

type reader func(string) (io.ReadCloser, error)

func connect(o options) (reader, func(), error) {
	if o.local != "" {
		return func(s string) (io.ReadCloser, error) { return os.Open(o.local + s) }, func() {}, nil
	}
	host, _, e := net.SplitHostPort(o.addr)
	if e != nil {
		return nil, nil, e
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Minute)
	c, e := net.DialTimeout("tcp", o.addr, 10*time.Second)
	if e != nil {
		cancel()
		return nil, nil, fmt.Errorf("连接考勤机 %s 失败：%w", o.addr, e)
	}
	stop := func() { cancel(); c.Close() }
	if e = c.SetDeadline(time.Now().Add(5 * time.Minute)); e != nil {
		stop()
		return nil, nil, e
	}
	init := &smb.NTLMInitiator{}
	if o.guest {
		init.User = "Guest"
	}
	dial := smb.Dialer{Initiator: init}
	session, e := dial.DialConn(ctx, c, host)
	if e != nil {
		stop()
		return nil, nil, fmt.Errorf("SMB 连接失败：%w", e)
	}
	session = session.WithContext(ctx)
	share, e := session.Mount(o.share)
	if e != nil {
		stop()
		return nil, nil, fmt.Errorf("打开共享 %s 失败：%w", o.share, e)
	}
	share = share.WithContext(ctx)
	path := strings.ReplaceAll(o.path, "/", "\\")
	return func(s string) (io.ReadCloser, error) { return share.Open(path + s) }, func() { share.Umount(); session.Logoff(); stop() }, nil
}

// Copy only the database and its transaction sidecars. SQLite rebuilds SHM locally.
func copyOne(open reader, suffix, target string) (string, error) {
	in, err := open(suffix)
	var remote *smb.ResponseError
	const noSuchFile = 0xC000000F
	if suffix != "" && (errors.Is(err, os.ErrNotExist) || errors.As(err, &remote) && remote.Code == noSuchFile) {
		return "absent", nil
	}
	if err != nil {
		return "", fmt.Errorf("读取 app.db%s 失败：%w", suffix, err)
	}
	defer in.Close()
	h := sha256.New()
	var dst io.Writer = h
	if target != "" {
		f, e := os.OpenFile(target+suffix, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
		if e != nil {
			return "", e
		}
		defer f.Close()
		dst = io.MultiWriter(f, h)
	}
	const limit = 4 << 30
	n, e := io.CopyBuffer(dst, io.LimitReader(in, limit+1), make([]byte, 256<<10))
	if e != nil {
		return "", e
	}
	if n > limit {
		return "", errors.New("数据库单文件超过 4 GiB")
	}
	if suffix == "" && n < 100 {
		return "", errors.New("数据库为空或不完整")
	}
	return fmt.Sprintf("%x", h.Sum(nil)), nil
}
func obtain(o options, local string) error {
	open, stop, e := connect(o)
	if e != nil {
		return e
	}
	defer stop()
	sums := map[string]string{}
	for _, dest := range []string{local, ""} {
		for _, suffix := range []string{"", "-wal", "-journal"} {
			sum, e := copyOne(open, suffix, dest)
			if e != nil {
				return e
			}
			if dest != "" {
				sums[suffix] = sum
			} else if sum != sums[suffix] {
				return errors.New("下载期间数据库有更新，请重试")
			}
		}
	}
	return nil
}
func snapshot(o options) (*sql.DB, func(), error) {
	if o.local == "" && (o.addr == "" || o.share == "") {
		return nil, nil, errors.New("请先在设置中填写数据库连接信息")
	}
	var err error
	for i := 0; i < 3; i++ {
		if i > 0 {
			time.Sleep(time.Duration(i*2) * time.Second)
		}
		tmp, e := os.MkdirTemp("", "weekly-")
		if e != nil {
			return nil, nil, e
		}
		name := filepath.Join(tmp, "app.db")
		err = obtain(o, name)
		if err == nil {
			var db *sql.DB
			uri := url.URL{Scheme: "file", Path: name, RawQuery: "mode=rw"}
			db, err = sql.Open("sqlite3", uri.String())
			if err == nil {
				db.SetMaxOpenConns(1)
				var status string
				_, err = db.Exec("PRAGMA trusted_schema=OFF")
				if err == nil {
					err = db.QueryRow("PRAGMA quick_check(1)").Scan(&status)
				}
				if err == nil && status != "ok" {
					err = errors.New("SQLite 完整性检查失败")
				}
				if err == nil {
					_, err = db.Exec("PRAGMA query_only=ON")
				}
				if err == nil {
					return db, func() { db.Close(); os.RemoveAll(tmp) }, nil
				}
				db.Close()
			}
		}
		os.RemoveAll(tmp)
		if o.local != "" {
			break
		}
	}
	return nil, nil, fmt.Errorf("无法取得可用的 SQLite 副本：%w", err)
}

type punch struct {
	UID  string
	Name string
	At   time.Time
}

func query(db *sql.DB, s span) ([]punch, error) {
	var total, invalid int64
	e := db.QueryRow("SELECT count(*),count(CASE WHEN touchTime IS NULL OR CAST(touchTime AS INTEGER) NOT BETWEEN 946656000000 AND 4102444799999 THEN 1 END) FROM SwipeCard").Scan(&total, &invalid)
	if e != nil {
		return nil, fmt.Errorf("检查 SwipeCard.touchTime 失败：%w", e)
	}
	if total == 0 {
		return nil, errors.New("SwipeCard 整表为空，未推进导出进度")
	}
	if invalid > 0 {
		return nil, fmt.Errorf("发现 %d 行无效时间，预期 2000–2099 年的 Unix 毫秒，请检查数据", invalid)
	}
	rows, e := db.Query(`SELECT coalesce(faceUid,''),coalesce(name,''), CAST(touchTime AS INTEGER) AS stamp
 FROM SwipeCard WHERE CAST(touchTime AS INTEGER)>=? AND CAST(touchTime AS INTEGER)<?
 ORDER BY stamp,name`, s.start.UnixMilli(), plus(s.end, 1).UnixMilli())
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	var result []punch
	for rows.Next() {
		var uid, name string
		var stamp int64
		if e = rows.Scan(&uid, &name, &stamp); e != nil {
			return nil, e
		}
		if len(result) >= 1048572 {
			return nil, errors.New("数据量过大，请分段导出")
		}
		if strings.TrimSpace(name) == "" {
			name = "（空姓名）"
		}
		result = append(result, punch{uid, name, time.UnixMilli(stamp).In(zone)})
	}
	return result, rows.Err()
}
