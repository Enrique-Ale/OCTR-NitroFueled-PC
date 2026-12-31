"""tools/fps_compare.py: kart trace parsing, falls and the player's gap between frame rates."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'tools'))
import fps_compare  # noqa: E402


def trace(rate, fall_at=None, drift=0.0, seconds=6.0, ground=False):
    """A log: slot 0 (player) drives along X at 3000 units/s, slot 1 (bot "Hatsune Miku (V6)") too; the bot
    falls 2000 units at fall_at and is put back 5000 units behind a second later."""
    lines = ['Perf: frames 30 ms 1000.0 worst 34.0']
    steps = int(seconds * rate)
    for i in range(1, steps + 1):
        t = i / rate
        bot_z = 500.0
        bot_x = 3000 * t
        if fall_at is not None and fall_at <= t < fall_at + 1:
            bot_z -= 2000 * (t - fall_at) / 0.5 if t < fall_at + 0.5 else 2000
        elif fall_at is not None and t >= fall_at + 1:
            bot_x -= 5000
        # the player is on a pipe's wall (gravity sideways) for the first half, then on flat ground
        fields = (f' 1 0.000 1.000 0.000 0.000 -1.000 0.000 980' if t < seconds / 2 else
                  ' 1 0.000 0.000 1.000 0.000 0.000 -1.000 980') if ground else ''
        lines.append(f'Kart trace: wall {int(t * 1000) + 5000} clock {t:.3f}'
                     f' | 0 {3000 * t + drift * t * t:.0f} 0 0{fields} here Bench'
                     f' | 1 {bot_x:.0f} 0 {bot_z:.0f} here Hatsune Miku (V6)')
    return '\n'.join(lines) + '\n'


class FpsCompare(unittest.TestCase):
    def test_parse_names_with_spaces(self):
        karts = fps_compare.parse(trace(30))
        self.assertEqual(sorted(karts), [0, 1])
        self.assertEqual(karts[1]['name'], 'Hatsune Miku (V6)')
        self.assertAlmostEqual(karts[0]['t'][-1], 6.0, places=2)

    def test_fall_counted_once(self):
        kart = fps_compare.parse(trace(30, fall_at=2.0))[1]
        events = fps_compare.falls(kart, 1500, 30000)
        self.assertEqual(len(events), 1)
        self.assertAlmostEqual(events[0]['t'], 2.4, delta=0.2)
        self.assertEqual(fps_compare.falls(fps_compare.parse(trace(30))[1], 1500, 30000), [])

    def test_report_by_fps(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, 'fps30-1.log').write_text(trace(30), encoding='utf-8')
            Path(folder, 'fps144-1.log').write_text(trace(144, fall_at=3.0, drift=50.0), encoding='utf-8')
            Path(folder, 'fps144-1.stdout.log').write_text('not a run', encoding='utf-8')
            rep = fps_compare.report(fps_compare.load(folder))
        self.assertEqual(rep['reference_fps'], 30)
        self.assertEqual(rep['by_fps'][30]['bot_falls'], 0)
        self.assertEqual(rep['by_fps'][144]['bot_falls'], 1)
        fast = next(r for r in rep['runs'] if r['fps'] == 144)
        gap = fast['player_gap']['vs fps30-1']
        self.assertAlmostEqual(gap['max'], 50 * 5.5 * 5.5, delta=60)   # drift * t^2, sampled every 0.5 s
        self.assertAlmostEqual(gap['at_10s'] or 0, 0)                     # the race is shorter than 10 s
        bot = fps_compare.parse(trace(144, fall_at=3.0))[1]
        self.assertLess(fps_compare.travelled(bot), 3000 * 6 + 2 * 2000)  # the putting back is not counted

    def test_air_gravity(self):
        flight = [max(0.0, 700 * t - 2250 * t * t) for t in (i / 30 for i in range(12))]
        kart = {'t': [i / 30 for i in range(12)], 'p': [(0, 0, z) for z in flight],
                'ground': [int(z == 0) for z in flight]}
        pull, flights = fps_compare.air_gravity(kart)
        self.assertEqual(flights, 1)
        self.assertAlmostEqual(pull, 4500, delta=1)
        self.assertEqual(fps_compare.air_gravity({'t': [], 'p': []}), (None, 0))

    def test_ground_and_pull(self):
        karts = fps_compare.parse(trace(30, ground=True))
        held = fps_compare.hold(karts[0])
        self.assertEqual(held['ground'], 1.0)
        self.assertAlmostEqual(held['pulled_into_surface'], 0.5, delta=0.02)
        self.assertIsNone(fps_compare.hold(karts[1]))   # an older build's trace: no ground fields


if __name__ == '__main__':
    unittest.main()
