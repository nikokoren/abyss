import contextlib
import copy
import hashlib
import json
import logging
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from PIL import Image
from .adapters import discover_many
from .imaging import render_for_source
from .tone import TONE_REVISION, display_variants
from .network import RangeVideo, TransferBudget
from .stills import download_image
from .publication import atomic_json, catalog, publish, read_json
from .registry import eligible
from .video import extract
from .search import search
from .preferences import load_model
from .presentation import choose, presentation, remember

log = logging.getLogger(__name__)


def utcnow():
    return datetime.now(timezone.utc).isoformat()


def candidates(source, recording, directory, args):
    start = time.monotonic()
    if recording.get('media_type') == 'image':
        budget = TransferBudget(min(args.max_bytes, source.get('max_search_bytes', args.max_bytes)))
        path, diagnostics = download_image(recording, source, directory, budget, 0)
        diagnostics.update(elapsed_seconds=round(time.monotonic() - start, 3),
                           upstream_requests=budget.requests, byte_budget=budget.limit,
                           candidates_requested=1, candidates_extracted=1, strategy='snapshot')
        return [(0, path)], diagnostics
    video = None
    if args.local_video:
        manager = contextlib.nullcontext(str(Path(args.local_video).resolve()))
    else:
        video = RangeVideo(recording['url'], source['allowed_hosts'], args.max_bytes)
        manager = video.bridge()
    with manager as url:
        frames, diagnostics = extract(url, directory, args.interval, args.candidates)
    diagnostics.update({'elapsed_seconds': round(time.monotonic() - start, 3),
                        'bytes_downloaded': video.bytes_read if video else 0,
                        'upstream_requests': video.requests if video else 0,
                        'recording_bytes': video.total if video else Path(args.local_video).stat().st_size,
                        'range_error': video.error if video else None})
    if video and video.error:
        raise RuntimeError('Range extraction incomplete: ' + video.error)
    return frames, diagnostics


def publish_candidate(source, args, candidate, diagnostics, context):
    recording, seconds, frame, metrics = candidate['recording'], candidate['seconds'], candidate['path'], candidate['quality']
    score = metrics['score']
    extracted = datetime.fromtimestamp(frame.stat().st_mtime, timezone.utc).isoformat()
    with Image.open(frame) as image:
        original_size = image.size
        display_image = image.convert('RGB') if args.method == 'native' else None
        variants = (display_variants(display_image, source.get('display_tone'))
                    if display_image is not None else {})
        processed = render_for_source(image, source, args.width, args.height, args.method,
                                      args.contrast, args.brightness)
    capture = None
    if recording.get('recorded_at'):
        stamp = datetime.fromisoformat(recording['recorded_at'].replace('Z', '+00:00'))
        if stamp.tzinfo is None:
            raise ValueError('Recording time requires a timezone')
        capture = (stamp + timedelta(seconds=seconds)).isoformat()
    metadata = {'source_id': source['id'], 'source_name': source['name'], 'source_type': source['type'],
                'description': source.get('description'), 'recorded_at': recording.get('recorded_at'),
                **{key: source.get(key) for key in ('location', 'location_label', 'depth_m', 'depth_label', 'depth_status', 'depth_evidence')},
                'frame_seconds': round(seconds, 3), 'captured_at': capture, 'extracted_at': extracted,
                'processed_at': utcnow(), 'published_at': utcnow(), 'original_url': recording['url'],
                'attribution': source['attribution'], 'attribution_url': source['attribution_url'],
                'attribution_embedded': bool(source.get('image_credit_lines')),
                'license': source['license'], 'license_url': source['license_url'],
                'acknowledgment': source.get('acknowledgment'),
                'data_doi': source.get('data_doi'),
                'rights_review_url': source.get('rights_review_url'),
                'timestamp_basis': source.get('timestamp_basis'),
                'processing_note': ('Full-resolution color photo for TRMNL, with native theme-aware credit. Downloadable still has a separate credit band. TRMNL resizes and dithers for the device.'
                                    if args.method == 'native' else 'Derived still: resized, contrast adjusted and rendered for e-paper'),
                'preference': diagnostics.get('preference'), 'selection_score': candidate.get('selection_score', score),
                'width': processed.width, 'height': processed.height, 'source_width': original_size[0],
                'source_height': original_size[1], 'color_mode': processed.mode,
                'method': args.method, 'quality': metrics,
                'selection_reason': ('Readable context view from time-spread recordings, selected using scene diversity and capture age'
                                     if source.get('framing_guide') and diagnostics.get('framing', {}).get('status') == 'active'
                                     else 'Best readable recent snapshot or video frame using quality, novelty and any active personal preference model'),
                **({'framing': {**diagnostics.get('framing', {}),
                                 **{k: candidate[k] for k in ('base_selection_score', 'framing_score', 'framing_bonus', 'scene_id') if k in candidate}}}
                   if source.get('framing_guide') else {}),
                'diagnostics': diagnostics, 'fixture': bool(args.local_video)}
    metadata['selection_context'] = context
    if variants:
        metadata['display_tone'] = {'revision': TONE_REVISION, 'depths': sorted(variants),
                                    'note': 'Device-only grayscale tone mapping per screen depth; TRMNL still resizes and dithers.'}
    publish(args.output, source, processed, metadata, args.base_url, display_image=display_image,
            display_variants=variants, update_latest=False)
    return metadata


def run_source(source, args):
    path = Path(args.output) / 'state' / f'{source["id"]}.json'
    directory = Path(args.output) / 'public' / 'sources' / source['id']
    state = read_json(path, {})
    now = utcnow()
    if state.get('retry_after') and now < state['retry_after'] and not args.force:
        log.info('%s cooling down until %s', source['id'], state['retry_after'])
        return 'cooldown'
    state['last_checked_at'] = now
    try:
        is_snapshot = source['adapter'] == 'ooi_image_directory'
        count = source.get('images_per_search', 9) if is_snapshot else getattr(args, 'recordings', 3)
        discovery = ({'window_hours': source['recording_window_hours']}
                     if not is_snapshot and source.get('recording_window_hours') else {})
        recordings = ([{'url': 'local-fixture', 'recorded_at': args.recorded_at}] if args.local_video
                      else discover_many(source, limit=count, **discovery))
        preference = load_model(getattr(args, 'preference_model', None))
        requested_model_id = preference['model_id'] if preference else None
        profile = {
            'delivery_revision': 3, 'selection_revision': 2, 'recording_limit': count,
            'width': args.width, 'height': args.height, 'method': args.method,
            'contrast': args.contrast, 'brightness': args.brightness,
            'preserve_frame': source.get('preserve_frame', False),
            'image_credit_lines': source.get('image_credit_lines', []),
            'scoring': source.get('scoring', {}),
            'search': {key: getattr(args, key, None) for key in
                       ('candidates', 'coarse_candidates', 'refine_candidates', 'refine_windows', 'interval', 'max_bytes')},
        }
        if discovery or source.get('search_mode') or source.get('framing_guide'):
            from .framing import load_guide
            guide = load_guide(source)
            profile['video_selection'] = {'window_hours': discovery.get('window_hours'),
                                          'search_mode': source.get('search_mode', 'ranked'),
                                          'framing_guide': guide['guide_id'] if guide else None,
                                          'scene_diversity': bool(source.get('scene_diversity')),
                                          'scene_history_limit': source.get('scene_history_limit', 6)}
        if source.get('display_tone'):
            # Only opted-in sources re-render when the tone mapping changes.
            profile['display_tone'] = [source['display_tone'], TONE_REVISION]
        render_profile = hashlib.sha256(json.dumps(profile, sort_keys=True).encode()).hexdigest()
        context = {'model_id': requested_model_id, 'profile': render_profile}
        same_profile = (state.get('preference_model_id') == requested_model_id
                        and state.get('render_profile') == render_profile)
        known = set(state.get('processed', [])) if same_profile else set()
        if discovery:
            # A processed URL is not reusable once its winner has left the
            # bounded session cache. Revisit it when the time-spread window
            # selects it again, rather than silently dropping that age slot.
            cached = read_json(directory / 'sessions.json', {'sessions': []})['sessions']
            known &= {m['original_url'] for m in cached if m.get('selection_context') == context}
        pending = [r for r in recordings if args.force or r['url'] not in known]
        if not pending:
            if discovery:
                # The time window can change even with no unseen URLs. Rechoose
                # from valid cached winners instead of pinning an expired image.
                oldest = datetime.now(timezone.utc) - timedelta(hours=discovery['window_hours'])
                urls = {r['url'] for r in recordings}
                cached = read_json(directory / 'sessions.json', {'sessions': []})['sessions']
                pool = [m for m in cached if m['original_url'] in urls and
                        m.get('selection_context') == context and m['quality']['score'] >= source.get('scoring', {}).get('min_score', .30)
                        and m.get('captured_at') and datetime.fromisoformat(m['captured_at']) > oldest]
                if not pool:
                    state.update(failures=0, last_result='no current cached candidates; retained last good image')
                    atomic_json(path, state)
                    return 'rejected'
                winner = dict(choose(pool, source, state.get('scene_history', []), datetime.now(timezone.utc)))
                if source.get('scene_diversity'):
                    winner['presentation'] = presentation(winner, source, state.get('scene_history', []), datetime.now(timezone.utc))
                previous = read_json(directory / 'latest.json', {})
                if any(winner.get(k) != previous.get(k) for k in ('image_url', 'original_url', 'frame_seconds')):
                    atomic_json(directory / 'latest.json', winner)
                    state.update(failures=0, last_result='selected cached winner',
                                 last_published_at=winner['published_at'])
                    state['history'] = (state.get('history', []) + [winner['quality']['fingerprint']])[-24:]
                    remember(state, winner, source, datetime.now(timezone.utc))
                    state.pop('retry_after', None)
                    atomic_json(path, state)
                    return 'published'
                remember(state, winner, source, datetime.now(timezone.utc))
            state.update(failures=0, last_result='unchanged')
            state.pop('retry_after', None)
            atomic_json(path, state)
            return 'unchanged'
        with tempfile.TemporaryDirectory(prefix='abyss-') as temporary:
            search_args = copy.copy(args)
            search_args.scene_history = state.get('scene_history', [])
            search_args.selection_now = now
            best, diagnostics, completed = search(source, pending, temporary, search_args, state.get('history', []))
            state['diagnostics'] = diagnostics
            context = {'model_id': diagnostics.get('preference', {}).get('model_id', requested_model_id),
                       'profile': render_profile}
            if best is None:
                raise RuntimeError('No candidate frames extracted from recent recordings: ' +
                                   '; '.join(e for r in diagnostics['recordings'] for e in r['errors'])[:1200])
            state.update(last_successful_retrieval=utcnow(), failures=0)
            state.pop('retry_after', None)
            processed_recordings = list(dict.fromkeys(state.get('processed', []) + completed))[-256:]
            minimum = source.get('scoring', {}).get('min_score', .30)
            index = read_json(directory / 'sessions.json', {'sessions': []})
            def cache_key(m):
                return (m['original_url'], m.get('framing', {}).get('scene_id')) if source.get('scene_diversity') else m['original_url']
            saved = {cache_key(m): m for m in index['sessions']}
            candidates_to_publish = [best] if is_snapshot else best.get('session_winners', [best])
            fresh = []
            for candidate in candidates_to_publish:
                if candidate['quality']['score'] >= minimum:
                    metadata = publish_candidate(source, args, candidate, diagnostics, context)
                    fresh.append(metadata)
                    if not is_snapshot:
                        saved[cache_key(metadata)] = metadata
            if not is_snapshot:
                ordered = sorted(saved.values(), key=lambda m: m.get('recorded_at') or '', reverse=True)
                recent = {r['url'] for r in recordings}
                if discovery:
                    # Preserve the selected older tour before filling optional
                    # history slots with newer, incompatible cached sessions.
                    active = [m for m in ordered if m['original_url'] in recent and m.get('selection_context') == context]
                    ordered = active + [m for m in ordered if m not in active]
                session_history = sorted(ordered[:source.get('scene_history_limit', 6)], key=lambda m: m.get('recorded_at') or '', reverse=True)
                atomic_json(directory / 'sessions.json', {'schema_version': 1, 'source_id': source['id'],
                            'updated_at': utcnow(), 'sessions': session_history})
                pool = [m for m in session_history if m['original_url'] in recent
                        and m.get('selection_context') == context and m['quality']['score'] >= minimum]
            else:
                pool = fresh
            if discovery:
                # Recheck at selection time: a long extraction must not promote
                # an expired cached frame as a new winner.
                oldest = datetime.now(timezone.utc) - timedelta(hours=discovery['window_hours'])
                pool = [m for m in pool if m.get('captured_at') and
                        datetime.fromisoformat(m['captured_at']) > oldest]
            state.update(processed=processed_recordings, preference_model_id=diagnostics.get('preference', {}).get('model_id', requested_model_id),
                         render_profile=render_profile)
            if not pool:
                state['last_result'] = 'no acceptable candidates; retained last good image'
                atomic_json(path, state)
                return 'rejected'
            selected = dict(choose(pool, source, state.get('scene_history', []), datetime.now(timezone.utc)))
            if source.get('scene_diversity'):
                selected['presentation'] = presentation(selected, source, state.get('scene_history', []), datetime.now(timezone.utc))
            previous = read_json(directory / 'latest.json', {})
            unchanged = (not args.force and selected.get('image_url') == previous.get('image_url')
                         and selected.get('original_url') == previous.get('original_url')
                         and selected.get('frame_seconds') == previous.get('frame_seconds'))
            if unchanged:
                selected = dict(selected, published_at=previous['published_at'])
            atomic_json(directory / 'latest.json', selected)
            if not unchanged:
                state['history'] = (state.get('history', []) + [selected['quality']['fingerprint']])[-24:]
            remember(state, selected, source, datetime.now(timezone.utc))
            state['last_published_at'] = selected['published_at']
            state['last_result'] = 'new session winners saved; current winner unchanged' if unchanged else 'published'
            atomic_json(path, state)
            return 'unchanged' if unchanged else 'published'
    except Exception as exc:
        failures = state.get('failures', 0) + 1
        state.update({'failures': failures, 'last_error': str(exc)[:2000], 'last_result': 'failed',
                      'retry_after': (datetime.now(timezone.utc) + timedelta(hours=min(48, 2 ** min(failures, 6)))).isoformat()})
        atomic_json(path, state)
        log.error('%s: %s', source['id'], exc)
        return 'failed'


def run(sources, args):
    (Path(args.output) / 'state').mkdir(parents=True, exist_ok=True)
    selected = [s for s in sources if eligible(s)]
    if args.source:
        requested = [s for s in selected if s['id'] == args.source]
        if not requested:
            log.warning('Unknown/unavailable selection; using first eligible source')
        selected = requested or selected[:1]
    results = {s['id']: run_source(s, args) for s in selected}
    catalog(args.output, sources, utcnow(), args.base_url)
    log.info('Results: %s', results or 'no validated sources; publication withheld')
    return results
