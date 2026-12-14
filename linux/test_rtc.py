"""No hardware or privileges required. All RTC operations use a fake clock."""
import unittest
from unittest.mock import patch
import rtc_wake as rtc


NOW = 1800000000
WEEK = 7 * 86400


class FakeClock:
    name = 'rtc0'

    def __init__(self):
        self.value = 0
        self.offset = 8 * 3600
        self.error = 0
        self.writes = []

    def now(self):
        return int(rtc.time.time()) + self.offset

    def read(self):
        return self.value

    def set(self, value):
        if self.value:
            raise RuntimeError('busy')
        self.writes.append(value)
        self.value = value + self.error

    def clear(self, expected):
        if self.value != expected:
            raise RuntimeError('changed')
        self.writes.append(0)
        self.value = 0


class AlarmTest(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        patcher = patch.object(rtc, 'device', return_value=self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.object(rtc, 'Clock', return_value=self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.object(rtc.time, 'time', return_value=NOW)
        self.time = patcher.start()
        self.addCleanup(patcher.stop)

    def test_weekly_and_local_hardware_time(self):
        target = NOW + WEEK
        state = rtc.reconcile({}, target)
        self.assertEqual(state['alarm'], target + self.clock.offset)
        self.assertEqual(state['when'], rtc.stamp(target))
        self.time.return_value = NOW + 60
        self.assertEqual(rtc.reconcile(state, target), state)
        self.assertEqual(len(self.clock.writes), 1)
        self.time.return_value = target
        self.clock.value = 0
        state = rtc.reconcile(state, target + WEEK)
        self.assertEqual(self.clock.read(), target + WEEK + self.clock.offset)
        self.assertEqual(rtc.reconcile(state, 0), {})
        self.assertFalse(self.clock.read())

    def test_change_schedule_and_detect_reset(self):
        state = rtc.reconcile({}, NOW + 1000)
        state = rtc.reconcile(state, NOW + 2000)
        self.assertEqual(self.clock.read(), self.clock.now() + 2000)
        self.clock.value = 0
        self.assertEqual(rtc.reconcile(state, NOW + 2000), state)
        self.assertTrue(self.clock.read())

    def test_do_not_replace_another_alarm(self):
        state = rtc.reconcile({}, NOW + 1000)
        self.clock.value = NOW + 50000
        with self.assertRaises(RuntimeError):
            rtc.reconcile(state, NOW + 2000)
        self.assertEqual(rtc.reconcile(state, 0), {})
        self.assertEqual(self.clock.read(), NOW + 50000)

    def test_mismatched_alarm_readback(self):
        self.clock.error = -86400
        with self.assertRaises(RuntimeError):
            rtc.reconcile({}, NOW + WEEK)
        self.assertEqual(self.clock.read(), 0)

    def test_disabled_needs_no_device(self):
        self.assertEqual(rtc.reconcile({}, 0), {})
        rtc.device.assert_not_called()


if __name__ == '__main__':
    unittest.main()
