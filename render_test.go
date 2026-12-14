package main

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func init() {
	rendererPath, _ = filepath.Abs("linux/pdf.py")
}
func TestPDFErrorMessages(t *testing.T) {
	cases := []struct {
		err          error
		detail, want string
	}{
		{errors.New("exit status 1"), "Fatal Python error: config_parse_cmdline: Permission denied by kysec", "KYSEC"},
		{os.ErrNotExist, "", "未找到"},
		{os.ErrPermission, "", "权限"},
		{errors.New("exit status 1"), "No module named 'PyQt5'", "PyQt5"},
	}
	for _, c := range cases {
		if got := renderError(c.err, c.detail).Error(); !strings.Contains(got, c.want) {
			t.Fatalf("unexpected %s", got)
		}
	}
}
