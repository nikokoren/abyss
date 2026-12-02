"""Source-specific framing references, separate from owner preference feedback."""
import json
from pathlib import Path
import numpy as np
from .preferences import FEATURE_SPACE, digest


def load_guide(source):
    path = source.get('framing_guide')
    if not path:
        return None
    guide = json.loads(Path(path).read_text())
    if (guide.get('schema_version') != 1 or guide.get('source_id') != source['id']
            or guide.get('feature_space') != FEATURE_SPACE
            or guide.get('guide_id') != digest({k: v for k, v in guide.items() if k != 'guide_id'})):
        raise ValueError('Invalid framing guide identity')
    for key in ('wide_centroid', 'close_centroid'):
        values = np.asarray(guide[key], dtype=float)
        if values.shape != (512,) or not np.isfinite(values).all() or abs(np.linalg.norm(values) - 1) > .001:
            raise ValueError('Invalid framing guide vector')
    for values in guide.get('scene_centroids', {}).values():
        values = np.asarray(values, dtype=float)
        if values.shape != (512,) or not np.isfinite(values).all() or abs(np.linalg.norm(values) - 1) > .001:
            raise ValueError('Invalid framing scene vector')
    if not 0 <= guide['weight'] <= .20 or not 0 <= guide['margin_start'] < guide['margin_full'] <= 2:
        raise ValueError('Invalid framing guide bounds')
    return guide


def favor_framing(preference, metrics, features, guide, minimum):
    result = dict(preference)
    if not guide:
        return result
    score = 0.0
    scene_id = None
    if features is not None:
        values = np.asarray(features, dtype=float)
        if values.shape != (518,) or not np.isfinite(values).all():
            raise ValueError('Invalid framing image features')
        appearance = values[6:]
        norm = np.linalg.norm(appearance)
        if norm:
            centroids = guide.get('scene_centroids') or {'overview': guide['wide_centroid']}
            margins = {key: float((appearance / norm) @ (np.asarray(value) - np.asarray(guide['close_centroid'])))
                       for key, value in centroids.items()}
            scene_id = max(margins, key=margins.get)
            margin = margins[scene_id]
            score = float(np.clip((margin - guide['margin_start']) /
                                  (guide['margin_full'] - guide['margin_start']), 0, 1))
    bonus = guide['weight'] * score if metrics['score'] >= minimum else 0
    result.update(base_selection_score=preference['selection_score'],
                  selection_score=round(preference['selection_score'] + bonus, 7),
                  framing_score=round(score, 7), framing_bonus=round(bonus, 7),
                  scene_id=scene_id if score >= .35 else None)
    return result
