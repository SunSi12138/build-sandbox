package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"
)

// Send the four fonts over the local pipe. Qt keeps them private to this PDF process.
func printInput(payload []byte) (io.Reader, error) {
	var parts []io.Reader
	for _, name := range []string{"FZXiaoBiaoSong-B05S.ttf", "simhei.ttf", "simfang.ttf", "times.ttf"} {
		data, err := fontBytes(name)
		if err != nil {
			return nil, err
		}
		parts = append(parts, bytes.NewBufferString(fmt.Sprintf("%d\n", len(data))), bytes.NewReader(data))
	}
	return io.MultiReader(append(parts, bytes.NewReader(payload))...), nil
}

// Use the installed renderer beside the application, independent of the
// working directory used by the desktop or the system service.
var rendererPath = func() string {
	exe, err := os.Executable()
	if err != nil {
		return ""
	}
	return filepath.Join(filepath.Dir(exe), "attendance-pdf.py")
}()

func renderError(err error, detail string) error {
	detail = strings.TrimSpace(detail)
	switch {
	case strings.Contains(strings.ToLower(detail), "kysec"):
		return errors.New("麒麟 KYSEC 拒绝启动 PDF 排版组件。请联系管理员核对考勤报表安装包及系统授权记录。")
	case errors.Is(err, os.ErrNotExist):
		return errors.New("未找到 PDF 排版组件或系统 Python 3，请重新安装考勤报表。")
	case errors.Is(err, os.ErrPermission):
		return errors.New("系统不允许启动 PDF 排版组件，请联系管理员核对应用安装权限。")
	case strings.Contains(detail, "No module named 'PyQt5"):
		return errors.New("系统缺少 PyQt5 组件，请使用软件管理器修复考勤报表的依赖。")
	}
	if len(detail) > 1100 {
		detail = detail[len(detail)-1100:]
	}
	return fmt.Errorf("PDF 排版未完成，%w %s", err, detail)
}

func weekday(t time.Time) string {
	return []string{"周日", "周一", "周二", "周三", "周四", "周五", "周六"}[t.Weekday()]
}
func validPDF(name string) bool {
	f, e := os.Open(name)
	if e != nil {
		return false
	}
	defer f.Close()
	st, e := f.Stat()
	if e != nil || st.Size() < 512 {
		return false
	}
	var head [5]byte
	var end [128]byte
	_, e = f.ReadAt(head[:], 0)
	if e != nil || string(head[:]) != "%PDF-" {
		return false
	}
	_, e = f.ReadAt(end[:], st.Size()-128)
	return e == nil && bytes.HasSuffix(bytes.TrimSpace(end[:]), []byte("%%EOF"))
}
func export(w io.Writer, s span, r report, c config) error {
	raw := make([][4]string, 0, len(r.Raw))
	if s.kind == "明细" {
		for _, p := range r.Raw {
			name, ok := r.Roster[p.UID]
			if !ok {
				name = p.Name + "（名单外）"
			}
			raw = append(raw, [4]string{name, p.UID, date(p.At), p.At.Format("15:04:05.000")})
		}
	}
	if s.kind == "统计" {
		r.Lines = nil
	} else {
		r.People = nil
	}
	if s.kind == "明细" {
		r.Lines = nil
	}
	// Do not send a full roster, unselected names or unrelated settings to the renderer.
	r.Roster = nil
	payload, e := json.Marshal(map[string]any{"Kind": s.kind, "Start": date(s.start), "End": date(s.end), "Data": r, "Raw": raw, "Unit": c.Setup.Unit, "Title": c.Setup.Title})
	if e != nil {
		return e
	}
	cmd := exec.Command(rendererPath)
	cmd.Stdin, e = printInput(payload)
	if e != nil {
		return e
	}
	cmd.Env = append(os.Environ(), "QT_QPA_PLATFORM=offscreen", "PYTHONIOENCODING=utf-8")
	var errlog bytes.Buffer
	cmd.Stderr = &errlog
	cmd.Stdout = w
	if e = cmd.Run(); e != nil {
		return renderError(e, errlog.String())
	}
	return nil
}
