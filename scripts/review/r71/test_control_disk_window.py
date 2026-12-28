"""Short live device measurements are opt-in and independent of API and log errors."""

from pathlib import Path
import sys
import unittest
from unittest.mock import call, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from lab_health import disk_window as window

EMPTY = window.Counters(0, 0, 0, 0, 0, 0)


class DeviceSamples(unittest.TestCase):
    def test_whole_drive_units_and_unsupported_kernel_layout(self):
        counters = ' '.join(map(str, range(1, 18)))
        with patch.object(Path, 'read_text', autospec=True, return_value=counters) as reader:
            self.assertEqual(window.read('nvme0n1'), window.Counters(3, 5, 7, 8, 16, 17))
            reader.assert_called_once_with(Path('/sys/class/block/nvme0n1/stat'))
            for invalid in (counters[:-3], counters.replace(' 8 ', ' -1 '), '', 'private'):
                reader.return_value = invalid
                with self.assertRaises(ValueError):
                    window.read('nvme0n1')

    def test_peak_mean_and_throughput_use_different_intervals_and_actual_duration(self):
        first = window.Counters(4096, 4, 2048, 28, 0, 0)
        last = window.Counters(4096, 8, 18432, 36, 3, 105)
        text = window.report([(1, 0, EMPTY), (2, 1, first), (4, 3, last)])
        self.assertIn('读 2.00、写 4.00 MiB/s', text)
        self.assertIn('写入平均耗时最高 7.00 ms（截至 08:00:01 的 1.0 秒，4 次）', text)
        self.assertIn('刷盘平均耗时最高 35.00 ms（截至 08:00:03 的 2.0 秒，3 次）', text)

    def test_missing_or_reset_counters_never_turn_into_zero_latency(self):
        data = [(0, 0, EMPTY), (1, 1, EMPTY)]
        self.assertIn('无写入完成记录，无刷盘完成记录', window.report(data))
        for end in [(0, 2, EMPTY), (2, 6, EMPTY), (2, 2, EMPTY._replace(flush_ms=-1))]:
            with self.assertRaises(ValueError):
                window.report([*data, end])

    def sample(self, devices, reader):
        fake_time = Mock()
        fake_time.monotonic.side_effect = range(10)
        fake_time.time.side_effect = range(10)
        with (patch.object(window, '_drive', side_effect=devices),
              patch.object(window, 'read', side_effect=reader),
              patch.object(window, 'time', fake_time)):
            result = {row.key: row for row in window.collect(2)}
        self.assertEqual(fake_time.sleep.call_args_list, [call(1), call(1)])
        self.assertNotIn('private', str(result))
        return result['control.disk_etcd'], result['control.disk_build']

    def test_missing_same_or_replaced_disk_does_not_suppress_the_other_drive(self):
        for devices in [
            ['nvme0n1', 'nvme0n1', 'nvme0n1'],
            ['nvme0n1', OSError('private'), 'nvme0n1'],
            ['nvme0n1', 'sda', 'nvme0n1', 'sdb'],
        ]:
            control, build = self.sample(devices, lambda _: EMPTY)
            self.assertEqual((control.status, build.status), ('ok', 'warn'))
            self.assertIn('nvme0n1', control.detail)
        control, build = self.sample(['nvme0n1', 'sda', 'sda'], [EMPTY, EMPTY, OSError('private'), EMPTY, EMPTY])
        self.assertEqual((control.status, build.status), ('warn', 'ok'))
        self.assertIn('sda', build.detail)

    def test_build_mount_required(self):
        with patch.object(Path, 'is_mount', return_value=False), patch.object(window.disk, 'device') as device:
            with self.assertRaises(ValueError):
                window._drive('/data')
            device.assert_not_called()
