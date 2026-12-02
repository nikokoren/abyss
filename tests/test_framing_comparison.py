import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image

from abyss.comparison import compare
from abyss.search import search
from test_abyss import args, source


class FramingComparisonTests(unittest.TestCase):
    def test_coverage_finds_moment_outside_ranked_neighborhood_with_same_seek_count(self):
        calls = []

        def extract(url, directory, positions, **kwargs):
            calls.extend(positions)
            frames = []
            for i, seconds in enumerate(positions):
                path = Path(directory) / f'{kwargs["prefix"]}-{i}.png'
                Image.new('L', (100, 80), 240 if round(seconds, 1) == 79.2 else 120).save(path)
                frames.append((seconds, path))
            return frames, {'extraction_errors': []}

        def quality(image, *unused):
            return {'score': image.getpixel((0, 0)) / 255, 'fingerprint': '0' * 256}

        with tempfile.TemporaryDirectory() as tmp:
            options = args(tmp, 'synthetic.mp4')
            options.interval = 1
            options.candidates = 4
            options.coarse_candidates = 2
            options.refine_candidates = 2
            options.refine_windows = 1
            record = [{'url': 'local-fixture', 'recorded_at': None}]
            with patch('abyss.search.probe', return_value=(120, 'h264')), \
                    patch('abyss.search.extract_positions', side_effect=extract), \
                    patch('abyss.search.quality', side_effect=quality):
                ranked, old, _ = search(source(), record, tmp, options)
                self.assertNotIn(79.2, calls)
                calls.clear()
                options.search_mode = 'coverage'
                coverage, new, _ = search(source(), record, tmp, options)
            self.assertAlmostEqual(coverage['seconds'], 79.2)
            self.assertAlmostEqual(calls[0], 2.4)
            self.assertAlmostEqual(calls[-1], 117.6)
            self.assertNotEqual(ranked['seconds'], coverage['seconds'])
            self.assertEqual(new['candidates_extracted'], old['candidates_extracted'])
            self.assertEqual(new['fine_extracted'], 0)
            self.assertEqual(new['candidates_extracted'], 4)

    def test_report_does_not_promote_dark_frames_or_overwrite_previous_run(self):
        def extract(url, directory, positions, **kwargs):
            path = Path(directory) / 'black.png'
            Image.new('RGB', (100, 80)).save(path)
            return [(s, path) for s in positions], {'extraction_errors': []}

        with tempfile.TemporaryDirectory() as tmp:
            options = args(tmp, 'synthetic.mp4')
            options.interval = 1
            output = Path(tmp) / 'comparison'
            with patch('abyss.search.probe', return_value=(120, 'h264')), \
                    patch('abyss.search.extract_positions', side_effect=extract):
                report = compare(source(), [{'url': 'local-fixture'}], output, options)
            self.assertTrue(report['complete'])
            self.assertTrue(report['fixture'])
            for run in report['runs'].values():
                self.assertIsNone(run['selected'])
                self.assertEqual(run['diverse_shortlist'], [])
                self.assertTrue(all(not c['accepted'] for c in run['candidates']))
            self.assertIn('SYNTHETIC FIXTURE', (output / 'index.html').read_text())
            self.assertTrue(json.loads((output / 'comparison.json').read_text())['complete'])
            with self.assertRaises(FileExistsError):
                compare(source(), [], output, options)

    def test_partial_extraction_is_reported_as_incomplete(self):
        with tempfile.TemporaryDirectory() as tmp:
            options = args(tmp, 'missing.mp4')
            with patch('abyss.search.probe', side_effect=RuntimeError('cannot decode')):
                report = compare(source(), [{'url': 'local-fixture'}], Path(tmp) / 'report', options)
            self.assertFalse(report['complete'])
            self.assertTrue(all(r['selected'] is None for r in report['runs'].values()))
