"""Choose fresh, different context views without weakening the quality gate."""
from datetime import datetime, timedelta, timezone


def scene(item):
    return item.get('scene_id') or item.get('framing', {}).get('scene_id')


def context_score(item):
    return item.get('framing_score', item.get('framing', {}).get('framing_score', 0))


def presentation(item, source, history, now):
    intrinsic = item['selection_score']
    if not source.get('scene_diversity'):
        return {'score': intrinsic}
    stamp = item.get('captured_at')
    if not stamp:
        recorded = item.get('recording', {}).get('recorded_at')
        if recorded:
            stamp = (datetime.fromisoformat(recorded) + timedelta(seconds=item.get('seconds', 0))).isoformat()
    age = max(0, (now - datetime.fromisoformat(stamp)).total_seconds() / 3600) if stamp else 48
    recent = [h['scene_id'] for h in history if
              timedelta(0) <= now - datetime.fromisoformat(h['selected_at']) < timedelta(hours=24)]
    penalty = 0
    for i, previous in enumerate(reversed(recent[-2:])):
        if scene(item) == previous:
            penalty = max(penalty, .22 if i == 0 else .10)
    freshness = .10 * min(age / source.get('recording_window_hours', 48), 1)
    return {'score': intrinsic - penalty - freshness, 'scene_id': scene(item),
            'scene_penalty': penalty, 'age_penalty': freshness, 'age_hours': age}


def choose(items, source, history=(), now=None):
    now = now or datetime.now(timezone.utc)
    minimum = source.get('scoring', {}).get('min_score', .30)
    items = [m for m in items if m.get('quality', {}).get('score', 1) >= minimum]
    if source.get('scene_diversity'):
        context = [m for m in items if context_score(m) >= .35 and scene(m)]
        items = context or items
    return max(items, key=lambda m: (presentation(m, source, history, now)['score'],
                                    m.get('recorded_at') or m.get('recording', {}).get('recorded_at') or '',
                                    -m.get('seconds', m.get('frame_seconds', 0))), default=None)


def remember(state, item, source, now):
    if source.get('scene_diversity') and scene(item):
        state['scene_history'] = (state.get('scene_history', []) +
                                  [{'scene_id': scene(item), 'selected_at': now.isoformat()}])[-2:]
