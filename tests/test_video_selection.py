import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from PIL import Image

from abyss.adapters import discover_many
from abyss.framing import favor_framing, load_guide
from abyss.preferences import digest
from abyss.pipeline import run_source
from test_abyss import source, args


class WindowDiscoveryTests(unittest.TestCase):
    def test_quarter_hour_burst_does_not_hide_older_tour_and_age_is_bounded(self):
        now = datetime(2026, 12, 2, 13, tzinfo=timezone.utc)
        s = {'adapter': 'ooi_directory'}
        def rec(stamp):
            return {'recorded_at': stamp, 'url': 'https://camera.example/' + stamp}
        pages = {
            2: [rec('2026-12-02T12:00:00+00:00'), rec('2026-12-02T11:45:00+00:00'),
                rec('2026-12-02T11:30:00+00:00'), rec('2026-12-02T12:45:00+00:00')],
            1: [rec('2026-12-01T12:00:00+00:00')],
            30: [rec('2026-11-30T15:15:00+00:00'), rec('2026-11-30T12:15:00+00:00')],
        }
        with patch('abyss.adapters.directory_recordings', side_effect=lambda s, d: pages[d.day]):
            records = discover_many(s, now, limit=3, window_hours=48)
        self.assertEqual([r['recorded_at'] for r in records], [
            '2026-12-02T12:00:00+00:00', '2026-12-01T12:00:00+00:00',
            '2026-11-30T15:15:00+00:00'])

    def test_sparse_window_has_no_duplicates_or_out_of_window_fallback(self):
        now = datetime(2026, 12, 2, 13, tzinfo=timezone.utc)
        records = [{'url': 'fresh', 'recorded_at': '2026-12-02T11:00:00+00:00'},
                   {'url': 'old', 'recorded_at': '2026-11-30T12:00:00+00:00'}]
        with patch('abyss.adapters.directory_recordings', return_value=records):
            result = discover_many({'adapter': 'ooi_directory'}, now, window_hours=48)
        self.assertEqual({r['url'] for r in result}, {'fresh'})


class FramingTests(unittest.TestCase):
    def guide(self):
        guide = {'schema_version': 1, 'source_id': 'camera',
                 'feature_space': 'resnet18-imagenet1k-v1+quality-v1',
                 'wide_centroid': [1.] + [0.] * 511,
                 'close_centroid': [0., 1.] + [0.] * 510,
                 'weight': .18, 'margin_start': .03, 'margin_full': .12}
        guide['guide_id'] = digest(guide)
        return guide

    def test_context_can_win_without_bypassing_quality_gate(self):
        guide = self.guide()
        wide = [0.] * 6 + guide['wide_centroid']
        close = [0.] * 6 + guide['close_centroid']
        old_wide = {'selection_score': .55, 'preference_score': .2}
        old_close = {'selection_score': .63, 'preference_score': .6}
        selected = favor_framing(old_wide, {'score': .8}, wide, guide, .3)
        detail = favor_framing(old_close, {'score': .9}, close, guide, .3)
        self.assertGreater(selected['selection_score'], detail['selection_score'])
        self.assertEqual(selected['base_selection_score'], .55)
        rejected = favor_framing(old_wide, {'score': .1}, wide, guide, .3)
        self.assertEqual(rejected['framing_bonus'], 0)
        self.assertEqual(old_wide['selection_score'], .55)

    def test_missing_encoder_preserves_original_ranking(self):
        result = favor_framing({'selection_score': .55}, {'score': .8}, None, self.guide(), .3)
        self.assertEqual(result['selection_score'], .55)
        self.assertEqual(result['framing_bonus'], 0)

    def test_wrong_camera_and_tampered_guide_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'guide.json'
            guide = self.guide(); p.write_text(json.dumps(guide))
            with self.assertRaises(ValueError):
                load_guide({'id': 'other', 'framing_guide': str(p)})
            guide['weight'] = .9; p.write_text(json.dumps(guide))
            with self.assertRaises(ValueError):
                load_guide({'id': 'camera', 'framing_guide': str(p)})


class SelectionCacheTests(unittest.TestCase):
    def test_window_is_used_cached_frames_are_reused_and_guide_changes_invalidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = source(); s.update(recording_window_hours=48, search_mode='coverage')
            guide = FramingTests().guide(); guide['source_id'] = s['id']
            guide['guide_id'] = digest({k: v for k, v in guide.items() if k != 'guide_id'})
            guide_path = Path(tmp) / 'guide.json'; guide_path.write_text(json.dumps(guide))
            s['framing_guide'] = str(guide_path)
            options = args(tmp)
            record = {'url': 'https://camera.example/fresh.mp4',
                      'recorded_at': (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()}
            sessions = Path(tmp) / 'public/sources/test-camera/sessions.json'
            sessions.parent.mkdir(parents=True)
            sessions.write_text(json.dumps({'sessions': [
                {'original_url': f'https://camera.example/previous-{i}.mp4',
                 'recorded_at': datetime.now(timezone.utc).isoformat(),
                 'selection_context': {'profile': 'previous-selection'}} for i in range(6)]}))
            def search(camera, recordings, directory, arguments, history):
                path = Path(directory) / 'frame.png'; Image.new('RGB', (100, 80), (80, 120, 100)).save(path)
                winner = {'recording': records[0], 'seconds': 0, 'path': path,
                          'quality': {'score': .8, 'fingerprint': '0' * 256},
                          'selection_score': .9, 'base_selection_score': .8,
                          'framing_score': .5, 'framing_bonus': .1}
                return winner, {'recordings': [], 'preference': {'model_id': None},
                                'framing': {'status': 'active', 'guide_id': guide['guide_id']}}, [record['url']]
            records = [record]
            with patch('abyss.pipeline.discover_many', return_value=records) as discover, \
                    patch('abyss.pipeline.search', side_effect=search) as select:
                self.assertEqual(run_source(s, options), 'published')
                discover.assert_called_with(s, limit=3, window_hours=48)
                self.assertEqual(run_source(s, options), 'unchanged')
                self.assertEqual(select.call_count, 1)
                guide['weight'] = .17
                guide['guide_id'] = digest({k: v for k, v in guide.items() if k != 'guide_id'})
                guide_path.write_text(json.dumps(guide))
                run_source(s, options)
                self.assertEqual(select.call_count, 2)
                # The processed ledger outlives the six-winner cache. An
                # evicted winner must be sampled again when selected later.
                saved_sessions = json.loads(sessions.read_text())
                saved_sessions['sessions'] = [m for m in saved_sessions['sessions']
                                               if m['original_url'] != record['url']]
                sessions.write_text(json.dumps(saved_sessions))
                run_source(s, options)
                self.assertEqual(select.call_count, 3)
            latest = json.loads((Path(tmp) / 'public/sources/test-camera/latest.json').read_text())
            self.assertEqual(latest['framing']['status'], 'active')
            self.assertEqual(latest['framing']['framing_bonus'], .1)
            self.assertEqual(len(json.loads(sessions.read_text())['sessions']), 6)
            # A change in the selected URL set must reuse the eligible cache,
            # even if its image bytes equal the previous recording's image.
            alternative = dict(latest, original_url='https://camera.example/alternative.mp4',
                               recorded_at=datetime.now(timezone.utc).isoformat(),
                               captured_at=datetime.now(timezone.utc).isoformat())
            sessions.write_text(json.dumps({'sessions': [alternative]}))
            state_path = Path(tmp) / 'state/test-camera.json'
            state = json.loads(state_path.read_text());state['processed'].append(alternative['original_url'])
            state_path.write_text(json.dumps(state))
            with patch('abyss.pipeline.discover_many', return_value=[{'url': alternative['original_url'],
                    'recorded_at': alternative['recorded_at']}]), patch('abyss.pipeline.search') as search:
                self.assertEqual(run_source(s, options), 'published')
                search.assert_not_called()
            self.assertEqual(json.loads((sessions.parent / 'latest.json').read_text())['original_url'], alternative['original_url'])

    def test_no_expired_frame_is_promoted_after_extraction(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = source(); s['recording_window_hours'] = 48
            old = {'url': s['video_url'], 'recorded_at':
                   (datetime.now(timezone.utc) - timedelta(hours=49)).isoformat()}
            def search(camera, recordings, directory, arguments, history):
                path = Path(directory) / 'frame.png'; Image.new('RGB', (100, 80), 'gray').save(path)
                return {'recording': old, 'seconds': 0, 'path': path,
                        'quality': {'score': .8, 'fingerprint': '0' * 256},
                        'selection_score': .8}, {'recordings': []}, [old['url']]
            with patch('abyss.pipeline.discover_many', return_value=[old]), \
                    patch('abyss.pipeline.search', side_effect=search):
                self.assertEqual(run_source(s, args(tmp)), 'rejected')
            self.assertFalse((Path(tmp) / 'public/sources/test-camera/latest.json').exists())
