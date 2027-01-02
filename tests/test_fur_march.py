"""The PC fur shader (gpu/shim/native_shaders/Fur_e5b3ee2d_ps.hlsl) passes over the steps that cannot
hit: the march must find the same strand, at the same step, as taking all of them."""
import math
import random
import re
import unittest

from paths import ROOT

SOURCE = ROOT / 'gpu/shim/native_shaders/Fur_e5b3ee2d_ps.hlsl'


def march(steps, mask, h0, dh, shorten, strand, first):
    """(step, height ratio) of the first hit, None without; and the samples taken."""
    i, samples = first, 0
    while i < steps:
        t = 1.0 - i / steps
        samples += 1
        r_w, near = strand(i)
        h, surface = dh * t + h0, mask - mask * r_w * shorten
        ratio = h / surface if surface else (math.inf if h > 0 else math.nan)
        if ratio <= 1.0 and near:
            return (i, ratio), samples
        i += 1.0
    return None, samples


class FurMarch(unittest.TestCase):
    def test_source(self):  # the line first_step() below repeats
        text = re.sub(r'\s+', ' ', SOURCE.read_text())
        self.assertIn('if (dh > 0.0f && cb[9].x >= 0.0f && cb[9].x <= 1.0f) '
                      'first = max(0.0f, floor(steps * (1.0f - (mask - h0) * rcp(dh))) - 1.0f);', text)

    def test_same_hit(self):
        rng, all_samples, samples = random.Random(1), 0, 0
        for _ in range(60000):
            steps = rng.choice([32.0, 12.0, rng.uniform(2, 32)])
            mask = rng.choice([0.0, 1.0, rng.random(), rng.random()])
            h0 = rng.choice([0.0, rng.random()])
            dh = rng.choice([0.0, rng.random(), -rng.random(), 1.0 - h0])
            shorten = rng.choice([0.0, 1.0, rng.random(), 1.5])
            texels = [(rng.random(), rng.random() < 0.2) for _ in range(33)]
            first = 0.0
            if dh > 0 and 0 <= shorten <= 1:
                first = max(0.0, math.floor(steps * (1.0 - (mask - h0) / dh)) - 1.0)
            whole, n = march(steps, mask, h0, dh, shorten, lambda i: texels[int(i)], 0.0)
            short, m = march(steps, mask, h0, dh, shorten, lambda i: texels[int(i)], first)
            self.assertEqual(whole, short)
            self.assertLessEqual(m, n)
            all_samples += n
            samples += m
        self.assertLess(samples, all_samples)


if __name__ == '__main__':
    unittest.main()
