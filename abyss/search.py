"""Coarse-to-fine ranking across a bounded set of recent recordings."""
import contextlib
import time
from datetime import datetime, timezone
from pathlib import Path
from PIL import Image
from .imaging import quality
from .preferences import ImageEncoder, load_model, rank
from .network import RangeVideo, TransferBudget
from .video import extract_positions, probe
from .stills import download_image
from .framing import load_guide, favor_framing
from .presentation import choose, presentation


def search(source, recordings, directory, args, history=()):
    started = time.monotonic()
    maximum = args.candidates
    coarse = min(getattr(args, 'coarse_candidates', 4), maximum)
    refinement_limit = getattr(args, 'refine_candidates', 4)
    windows = getattr(args, 'refine_windows', 2)
    if not 1 <= maximum <= 48 or not 1 <= coarse <= 48 or not 0 <= refinement_limit <= 48 or not 1 <= windows <= 8:
        raise ValueError('Invalid coarse/fine search limits')
    if args.interval < 1 or not 1 <= len(recordings) <= 12:
        raise ValueError('Invalid interval or recording count')
    mode = getattr(args, 'search_mode', source.get('search_mode', 'ranked'))
    if mode not in ('ranked', 'coverage'):
        raise ValueError('Unknown search mode')
    # Spend the same planned seek count on temporal coverage rather than
    # revisiting high-scoring close-ups. This is an experiment, not a wide-shot detector.
    extra = refinement_limit if mode == 'coverage' else 0
    if mode == 'coverage':
        refinement_limit = 0
    budget = TransferBudget(min(args.max_bytes, source.get('max_search_bytes', args.max_bytes)))
    sessions, candidates = [], []
    profile = source.get('scoring', {})
    scene_history = getattr(args, 'scene_history', [])
    selection_now = datetime.fromisoformat(args.selection_now) if getattr(args, 'selection_now', None) else datetime.now(timezone.utc)
    def utility(candidate):
        return presentation(candidate, source, scene_history, selection_now)['score']
    model = load_model(getattr(args, 'preference_model', None))
    guide = load_guide(source)
    encoder = getattr(args, 'preference_encoder', None)
    sink = getattr(args, 'review_sink', None)
    preference_error = None
    if (model or guide) and encoder is None:
        try:
            encoder = ImageEncoder()
        except Exception as exc:
            preference_error = str(exc)[:500]
            model = None

    def score_frames(frames, session, stage):
        nonlocal model, encoder, preference_error
        for seconds, path in frames:
            with Image.open(path) as image:
                metrics = quality(image, history, profile.get('novelty_weight', .12))
                try:
                    features = encoder.encode(image, metrics) if encoder else None
                except Exception as exc:
                    if sink:
                        raise
                    preference_error = str(exc)[:500]
                    model, encoder, features = None, None, None
                    for previous in candidates:
                        previous.update(favor_framing(rank(previous['quality'], None, None),
                                                     previous['quality'], None, guide,
                                                     profile.get('min_score', .30)))
                preference = rank(metrics, features, model)
                preference = favor_framing(preference, metrics, features, guide, profile.get('min_score', .30))
                candidate = {'recording': session['recording'], 'seconds': seconds,
                             'path': path, 'quality': metrics, 'stage': stage,
                             'session': session, **preference}
                candidates.append(candidate)
                if sink:
                    sink(candidate, image, features)
            session['positions'].add(round(seconds, 3))

    with contextlib.ExitStack() as stack:
        for index, recording in enumerate(recordings):
            session = {'recording': recording, 'video': None, 'positions': set(),
                       'errors': [], 'coarse_requested': 0, 'coarse_extracted': 0,
                       'fine_requested': 0, 'fine_extracted': 0, 'index': index}
            sessions.append(session)
            try:
                if recording.get('media_type') == 'image':
                    session['coarse_requested'] = 1
                    path, details = download_image(recording, source, directory, budget, index)
                    session.update(details, coarse_extracted=1)
                    score_frames([(0, path)], session, 'snapshot')
                    continue
                if args.local_video:
                    url = str(Path(args.local_video).resolve())
                else:
                    session['video'] = RangeVideo(recording['url'], source['allowed_hosts'],
                                                  args.max_bytes, budget=budget)
                    url = stack.enter_context(session['video'].bridge())
                session['url'] = url
                duration, codec = probe(url)
                session.update(duration=duration, codec=codec)
                additional = extra // len(recordings) + (index < extra % len(recordings))
                count = min(maximum, coarse + additional, max(1, int(duration // args.interval)))
                positions = [duration * (i + .5) / count for i in range(count)]
                if mode == 'coverage' and count > 1:
                    # Include early/late camera poses that midpoint sampling
                    # misses, without seeking onto the file's exact end.
                    positions = [duration * (.02 + .96 * i / (count - 1)) for i in range(count)]
                session['spacing'] = duration / count
                session['coarse_requested'] = count
                frames, details = extract_positions(url, directory, positions, duration=duration,
                                                     codec=codec, prefix=f'r{index}-coarse')
                session['coarse_extracted'] = len(frames)
                session['errors'].extend(details['extraction_errors'])
                score_frames(frames, session, 'coarse')
            except Exception as exc:
                session['errors'].append(str(exc)[:1500])

        # Only refine promising, technically usable moments. Deduplicate offsets
        # within a recording and honor both total and per-recording candidate caps.
        promising = sorted(candidates, key=utility, reverse=True)
        # Refine each recording's strongest moment before revisiting one session.
        leaders = []
        for session in sessions:
            leader = next((c for c in promising if c['session'] is session), None)
            if leader:
                leaders.append(leader)
        promising = sorted(leaders, key=utility, reverse=True) + [
            c for c in promising if not any(c is leader for leader in leaders)]
        chosen, used = [], 0
        for candidate in promising:
            session = candidate['session']
            if session['recording'].get('media_type') == 'image':
                continue  # An immutable snapshot has no adjacent video moments.
            if candidate['quality']['score'] < profile.get('min_score', .30):
                continue
            if session['errors'] or (session['video'] and session['video'].error):
                continue
            if any(c['session'] is session and abs(c['seconds'] - candidate['seconds']) < session['spacing'] / 2 for c in chosen):
                continue
            if len(chosen) >= windows or used >= refinement_limit:
                break
            room = maximum - len(session['positions'])
            slots = min(room, 2, refinement_limit - used)
            if slots <= 0:
                continue
            offset = session['spacing'] / 4
            positions = [round(max(0, min(session['duration'] - .001, candidate['seconds'] + sign * offset)), 3)
                         for sign in (-1, 1)]
            positions = [p for p in dict.fromkeys(positions) if p not in session['positions']][:slots]
            if not positions:
                continue
            chosen.append(candidate)
            used += len(positions)
            session['fine_requested'] += len(positions)
            try:
                frames, details = extract_positions(session['url'], directory, positions,
                                                     duration=session['duration'], codec=session['codec'],
                                                     prefix=f'r{session["index"]}-fine{len(chosen)}')
                session['fine_extracted'] += len(frames)
                session['errors'].extend(details['extraction_errors'])
                score_frames(frames, session, 'fine')
            except Exception as exc:
                session['errors'].append(str(exc)[:1500])

    reports, completed = [], []
    for session in sessions:
        video = session['video']
        errors = list(session['errors'])
        if video and video.error and video.error not in errors:
            errors.append(video.error)
        complete = (not errors and session['coarse_extracted'] == session['coarse_requested'] > 0
                    and session['fine_extracted'] == session['fine_requested'])
        if complete:
            completed.append(session['recording']['url'])
        reports.append({'recording': session['recording'], 'complete': complete,
                        'duration_seconds': session.get('duration'), 'codec': session.get('codec'),
                        'coarse_requested': session['coarse_requested'], 'coarse_extracted': session['coarse_extracted'],
                        'fine_requested': session['fine_requested'], 'fine_extracted': session['fine_extracted'],
                        'bytes_downloaded': video.bytes_read if video else session.get('bytes_downloaded', 0),
                        'upstream_requests': video.requests if video else int(session.get('bytes_downloaded', 0) > 0), 'errors': errors,
                        'decoded_size': session.get('decoded_size'),
                        'original_size': session.get('original_size'),
                        'recording_bytes': video.total if video else None})
    winners = []
    for session in sessions:
        group = [c for c in candidates if c['session'] is session]
        usable = [c for c in group if c['quality']['score'] >= profile.get('min_score', .30)]
        winner = choose(usable, source, scene_history, selection_now) if usable else max(group, key=lambda c: c['quality']['score'], default=None)
        if winner:
            if source.get('scene_diversity'):
                families = {c.get('scene_id') for c in usable if c.get('scene_id') and c.get('framing_score', 0) >= .35}
                winners.extend(choose([c for c in usable if c.get('scene_id') == family], source, scene_history, selection_now)
                               for family in sorted(families))
                if not families:
                    winners.append(winner)
            else:
                winners.append(winner)
    usable = [c for c in winners if c['quality']['score'] >= profile.get('min_score', .30)]
    selected = choose(usable, source, scene_history, selection_now) if usable else max(winners, key=lambda c: c['quality']['score'], default=None)
    best = dict(selected) if selected else None
    if best:
        best['session_winners'] = winners
    diagnostics = {'search_mode': mode, 'strategy': 'recent_snapshots' if all(r.get('media_type') == 'image' for r in recordings) else 'coarse_to_fine',
                   'framing': {'guide_id': guide['guide_id'] if guide else None,
                               'status': 'active' if guide and encoder else 'unavailable' if guide else 'disabled',
                               'error': preference_error if guide else None},
                   'preference': {'model_id': model['model_id'] if model else None,
                                  'status': 'active' if model else 'quality_fallback', 'error': preference_error}, 'recordings_considered': len(recordings),
                   'candidates_extracted': len(candidates), 'coarse_extracted': sum(s['coarse_extracted'] for s in sessions),
                   'images_extracted': sum(c['stage'] == 'snapshot' for c in candidates),
                   'fine_extracted': sum(s['fine_extracted'] for s in sessions),
                   'bytes_downloaded': budget.used, 'byte_budget': budget.limit,
                   'upstream_requests': budget.requests,
                   'search_complete': all(r['complete'] for r in reports),
                   'budget_exhausted': any('budget' in e.lower() for r in reports for e in r['errors']),
                   'elapsed_seconds': round(time.monotonic() - started, 3), 'recordings': reports,
                   'candidate_scores': [{'recording_url': c['recording']['url'], 'frame_seconds': c['seconds'],
                                         'stage': c['stage'], 'selection_score': c['selection_score'],
                                         'preference_score': c['preference_score'],
                                         **{k: c[k] for k in ('base_selection_score', 'framing_score', 'framing_bonus') if k in c},
                                         **c['quality']} for c in candidates]}
    diagnostics['session_winners'] = [{'recording_url': c['recording']['url'], 'frame_seconds': c['seconds'],
        'quality_score': c['quality']['score'], 'selection_score': c['selection_score'],
        'accepted': c['quality']['score'] >= profile.get('min_score', .30)} for c in winners]
    return best, diagnostics, completed
