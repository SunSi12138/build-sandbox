#!/usr/bin/python3 -I
"""One RTC alarm owned by the system timer. No database or document access."""
import datetime
import fcntl
import json
import os
from pathlib import Path
import pwd
import re
import subprocess
import sys
import tempfile
import time

BASE = Path('/var/lib/kylin-attendance')
APP = '/usr/lib/kylin-attendance/weekly-attendance'
RTC = Path('/sys/class/rtc')
BEIJING = datetime.timezone(datetime.timedelta(hours=8))


def stamp(seconds):
    return datetime.datetime.fromtimestamp(seconds, BEIJING).strftime('%Y-%m-%d %H:%M')


def device(name=''):
    candidates = sorted(RTC.glob('rtc[0-9]*'), key=lambda d: int(d.name[3:]))
    for d in candidates:
        if name and d.name != name:
            continue
        if (d / 'wakealarm').exists() and (d / 'since_epoch').exists():
            return d
    raise RuntimeError('未找到可用的 RTC 闹钟接口，请检查主板和驱动。')


class Clock:
    def __init__(self, path):
        self.path = path
        self.name = path.name

    def now(self):
        return int((self.path / 'since_epoch').read_text().strip())

    def read(self):
        return int((self.path / 'wakealarm').read_text().strip() or '0')

    def clear(self, expected):
        if not expected or self.read() != expected:
            raise RuntimeError('RTC 闹钟已变动，未清除。')
        (self.path / 'wakealarm').write_text('0\n')
        if self.read():
            raise RuntimeError('闹钟未能撤销，请检查系统 RTC。')

    def set(self, value):
        if self.read():
            raise RuntimeError('已有其他 RTC 闹钟，未覆盖。')
        (self.path / 'wakealarm').write_text(str(value) + '\n')


def program(clock, target):
    # Use the RTC's own time base, including on systems using local hardware time.
    wall = int(time.time())
    base = clock.now()
    goal = base + target - wall
    if target <= wall:
        raise RuntimeError('目标时间已到，请等待下次同步。')
    clock.set(goal)
    actual = clock.read()
    if not actual or actual <= base or abs(actual - goal) > 60:
        if actual:
            clock.clear(actual)
        raise RuntimeError('闹钟回读不符，可能超出 RTC 支持的跨度。')
    return actual, wall + actual - base


def save(state):
    data = json.dumps(state, ensure_ascii=False, sort_keys=True)
    path = BASE / 'rtc.json'
    if path.exists() and path.read_text(encoding='utf8') == data:
        return
    fd, tmp = tempfile.mkstemp(dir=str(BASE))
    try:
        with os.fdopen(fd, 'w', encoding='utf8') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            os.fchmod(f.fileno(), 0o644)
        os.replace(tmp, str(path))
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def request(uid):
    # Read the profile only in a separate process running as the task owner.
    account = pwd.getpwuid(uid)
    if uid <= 0 or account.pw_uid != uid:
        raise RuntimeError('请从普通用户桌面安装任务。')

    def drop():
        os.setgroups([])
        os.setgid(account.pw_gid)
        os.setuid(uid)

    env = {'HOME': account.pw_dir, 'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'}
    value = subprocess.check_output([APP, '-next-wake'], preexec_fn=drop, env=env,
                                    cwd='/', stdin=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, timeout=8).strip()
    if not re.fullmatch(rb'[0-9]{1,12}', value):
        raise RuntimeError('唤醒计划格式无效。')
    target = int(value)
    now = int(time.time())
    if target and not now < target <= now + 32 * 86400:
        raise RuntimeError('唤醒计划超出有效范围。')
    return target


def reconcile(state, target):
    owned = state.get('alarm', 0)
    if not target and not owned:
        return {}
    clock = Clock(device(state.get('device', '') if owned else ''))
    actual = clock.read()
    if actual and actual != owned:
        if not target:
            return {}
        occupied = stamp(int(time.time()) + actual - clock.now())
        raise RuntimeError('%s 已有其他闹钟（北京时间 %s），未覆盖。' % (clock.name, occupied))
    if actual:
        remaining = actual - clock.now()
        if target and remaining > 0 and abs(int(time.time()) + remaining - target) <= 60:
            return dict(device=clock.name, alarm=actual, target=target,
                        when=stamp(int(time.time()) + remaining))
        clock.clear(owned)
    if not target:
        return {}
    actual, wall = program(clock, target)
    return dict(device=clock.name, alarm=actual, target=target, when=stamp(wall))


def explain(err):
    if isinstance(err, RuntimeError):
        return str(err)
    if isinstance(err, OSError):
        return 'RTC 接口操作失败（%s）。请检查设备、权限或定时跨度。' % err.strerror
    return '无法读取唤醒计划或 RTC 状态，请检查定时任务。'


def main(args):
    if os.geteuid() != 0:
        raise RuntimeError('需要系统授权。')
    os.umask(0o022)
    BASE.mkdir(mode=0o755, exist_ok=True)
    with (BASE / 'rtc.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = BASE / 'rtc.json'
        state = json.loads(path.read_text(encoding='utf8')) if path.exists() else {}
        try:
            if args == ['remove']:
                result = reconcile(state, 0)
            elif len(args) == 2 and args[0] == 'sync' and args[1].isdigit():
                result = reconcile(state, request(int(args[1])))
            else:
                raise RuntimeError('唤醒操作无效。')
        except Exception as err:
            state['error'] = explain(err)
            save(state)
            raise
        save(result)


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except Exception as exc:
        sys.stderr.buffer.write((explain(exc) + '\n').encode('utf8'))
        sys.exit(1)
