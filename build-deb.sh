#!/usr/bin/env bash
set -euo pipefail
umask 022
cd "$(dirname "$0")"
case "${1-arm64}" in
  arm64|amd64) arches=("${1-arm64}") ;;
  all) arches=(arm64 amd64) ;;
  *) echo "用法: $0 [arm64|amd64|all]" >&2; exit 2 ;;
esac
flags=(-mod=readonly -buildvcs=false)
case "${EMBED_FONTS:-0}" in
  0) ;;
  1)
    for face in FZXiaoBiaoSong-B05S simhei simfang times; do
      [[ -s "fonts/$face.ttf" ]] || { echo "缺少 fonts/$face.ttf，详见 fonts/README.md" >&2; exit 1; }
    done
    flags+=(-tags=localfonts) ;;
  *) echo 'EMBED_FONTS 只能为 0 或 1' >&2; exit 2 ;;
esac

unset GOOS GOARCH
export CGO_ENABLED=0
/usr/bin/python3 -I - <<'PY'
from pathlib import Path
from PyQt5 import QtCore, QtGui, QtWidgets
for file in Path("linux").glob("*.py"):
    compile(file.read_bytes(), str(file), "exec")
PY
/usr/bin/python3 linux/test_rtc.py
bash -n linux/configure-timer
sh -n packaging/prerm
go test "${flags[@]}" ./...
go vet "${flags[@]}" ./...

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir -p dist
version=$(sed -n 's/^Version: //p' packaging/control)
for arch in "${arches[@]}"; do
  root="$work/$arch"
  app="$root/usr/lib/kylin-attendance"
  deb="kylin-attendance_${version}_${arch}.deb"
  install -d "$app" "$root/DEBIAN"
  GOOS=linux GOARCH="$arch" go build "${flags[@]}" -trimpath -ldflags='-s -w' -o "$app/weekly-attendance" .
  chmod 755 "$app/weekly-attendance"
  install -m755 linux/window.py linux/configure-timer linux/rtc_wake.py "$app/"
  install -m755 linux/pdf.py "$app/attendance-pdf.py"
  install -Dm644 linux/weekly-attendance-rtc@.service "$root/lib/systemd/system/weekly-attendance-rtc@.service"
  install -m644 linux/weekly-attendance.{timer,service} "$app/"
  install -Dm644 linux/kylin-attendance.desktop "$root/usr/share/applications/kylin-attendance.desktop"
  install -Dm644 THIRD-PARTY.txt "$root/usr/share/doc/kylin-attendance/copyright"
  install -m755 packaging/prerm "$root/DEBIAN/prerm"
  sed "s/@ARCH@/$arch/g" packaging/control > "$root/DEBIAN/control"
  (cd "$root" && find usr lib -type f -print0 | LC_ALL=C sort -z | xargs -0 md5sum > DEBIAN/md5sums)
  dpkg-deb --root-owner-group -Zxz -z3 --build "$root" "$work/$deb"
  mv -f "$work/$deb" "dist/$deb"
  (cd dist && sha256sum "$deb" > "$deb.sha256" && sha256sum -c "$deb.sha256")
done
