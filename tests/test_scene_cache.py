import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from PIL import Image

from abyss.pipeline import run_source
from abyss.preferences import FEATURE_SPACE, digest
from test_abyss import args, source


class SceneCacheTests(unittest.TestCase):
    def test_multiple_scenes_survive_and_rotate_from_cache_without_decoding(self):
        def vector(i):
            v = [0.] * 512; v[i] = 1.
            return v
        guide = {'schema_version': 1, 'source_id': 'test-camera', 'feature_space': FEATURE_SPACE,
                 'wide_centroid': vector(0), 'close_centroid': vector(3),
                 'scene_centroids': {name: vector(i) for i, name in enumerate(('overview', 'base', 'plume'))},
                 'weight': .18, 'margin_start': .03, 'margin_full': .12}
        guide['guide_id'] = digest(guide)
        class Encoder:
            def encode(self, image, metrics):
                return [0.] * 6 + vector(image.getpixel((0, 0))[0] - 100)
        def frames(url, directory, positions, **kwargs):
            result = []
            for i, seconds in enumerate(positions):
                p = Path(directory) / f'{i}.png'
                Image.new('RGB', (100, 80), (100+i, 120, 100)).save(p)
                result.append((seconds, p))
            return result, {'extraction_errors': []}
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'guide.json'; p.write_text(json.dumps(guide))
            s = source(); s.update(framing_guide=str(p), search_mode='coverage', scene_diversity=True,
                                    scene_history_limit=12, recording_window_hours=48)
            options = args(tmp, 'synthetic.mp4'); options.preference_encoder = Encoder()
            options.recorded_at = (datetime.now(timezone.utc)-timedelta(hours=1)).isoformat()
            with patch('abyss.search.probe', return_value=(120, 'h264')), \
                    patch('abyss.search.extract_positions', side_effect=frames), \
                    patch('abyss.search.quality', return_value={'score': .8, 'fingerprint': '0'*256}):
                self.assertEqual(run_source(s, options), 'published')
            directory = Path(tmp) / 'public/sources/test-camera'
            cached = json.loads((directory / 'sessions.json').read_text())['sessions']
            self.assertEqual(len(cached), 3)
            self.assertEqual(len({m['original_url'] for m in cached}), 1)
            self.assertEqual({m['framing']['scene_id'] for m in cached}, {'overview', 'base', 'plume'})
            sequence = [json.loads((directory / 'latest.json').read_text())['framing']['scene_id']]
            with patch('abyss.pipeline.search') as search:
                for _ in range(2):
                    self.assertEqual(run_source(s, options), 'published')
                    sequence.append(json.loads((directory / 'latest.json').read_text())['framing']['scene_id'])
                search.assert_not_called()
            self.assertEqual(len(set(sequence)), 3)
