"""Offline review of current ranking versus broader temporal sampling.

No framing labels are inferred and no publication or preference state is written.
"""
import copy
import html
from pathlib import Path
from .imaging import similarity
from .publication import atomic_json
from .search import search


def compare(source, recordings, output, args, history=()):
    output = Path(output)
    # Keep old reports from being mistaken for a newly completed comparison.
    output.mkdir(parents=True, exist_ok=False)
    minimum = source.get('scoring', {}).get('min_score', .30)
    report = {'schema_version': 1, 'source_id': source['id'],
              'fixture': bool(args.local_video), 'recordings': recordings,
              'note': 'Temporal coverage is not a wide-view classifier. Review framing visually; no training labels were added.',
              'attribution': source['attribution'], 'license': source['license'],
              'runs': {}}
    sections = []
    for mode in ('ranked', 'coverage'):
        directory = output / mode
        directory.mkdir()
        captured = []

        def capture(candidate, image, features):
            name = f'{len(captured):03}.jpg'
            preview = image.convert('RGB')
            preview.thumbnail((640, 480))
            preview.save(directory / name, quality=90)
            captured.append({'recording_url': candidate['recording']['url'],
                             'frame_seconds': candidate['seconds'], 'preview': f'{mode}/{name}',
                             'quality': candidate['quality']})

        options = copy.copy(args)
        options.search_mode = mode
        options.review_sink = capture
        best, diagnostics, completed = search(source, recordings, directory, options, history)
        # Scores are finalized after possible encoder fallback; do not retain
        # scores captured before a failed encoder changes the ranking.
        scores = diagnostics['candidate_scores']
        for item, score in zip(captured, scores):
            item.update(selection_score=score['selection_score'], stage=score['stage'],
                        accepted=score['score'] >= minimum)
        usable = sorted((c for c in captured if c['accepted']),
                        key=lambda c: c['selection_score'], reverse=True)
        shortlist = []
        for item in usable:
            if not any(similarity(item['quality']['fingerprint'], other['quality']['fingerprint']) >= .85
                       for other in shortlist):
                shortlist.append(item)
            if len(shortlist) == 4:
                break
        selected = next((c for c in captured if best and c['recording_url'] == best['recording']['url']
                         and c['frame_seconds'] == best['seconds']), None)
        if selected and not selected['accepted']:
            selected = None
        report['runs'][mode] = {'diagnostics': diagnostics, 'completed_recordings': completed,
                                'selected': selected, 'diverse_shortlist': shortlist,
                                'candidates': captured}
        cards = []
        for item in captured:
            labels = []
            if item is selected:
                labels.append('Winner')
            if any(item is c for c in shortlist):
                labels.append('Review alternative')
            if not item['accepted']:
                labels.append('Rejected by quality gate')
            cards.append(f'<figure><img src="{item["preview"]}" alt="Candidate frame">'
                         f'<figcaption>{html.escape(" · ".join(labels))}<br>'
                         f'{html.escape(item["recording_url"].rsplit("/", 1)[-1])}<br>'
                         f'{item["frame_seconds"]:.1f}s · quality {item["quality"]["score"]:.3f}'
                         f' · rank {item["selection_score"]:.3f}</figcaption></figure>')
        sections.append(f'<h2>{mode}</h2><p>{diagnostics["candidates_extracted"]} frames; '
                        f'{diagnostics["bytes_downloaded"]:,} video bytes; '
                        f'complete: {diagnostics["search_complete"]}</p><div class="grid">'
                        + ''.join(cards) + '</div>')
    report['complete'] = all(r['diagnostics']['search_complete'] and
                             (not source.get('framing_guide') or
                              r['diagnostics']['framing']['status'] == 'active') and
                             (not getattr(args, 'preference_model', None) or
                              r['diagnostics']['preference']['status'] == 'active')
                             for r in report['runs'].values())
    atomic_json(output / 'comparison.json', report)
    winner_cards = []
    for mode, run in report['runs'].items():
        selected = run['selected']
        winner_cards.append(f'<figure><h2>{mode} winner</h2>' +
                            (f'<img src="{selected["preview"]}" alt="{mode} winner">'
                             f'<figcaption>{selected["frame_seconds"]:.1f}s · '
                             f'{html.escape(selected["recording_url"].rsplit("/", 1)[-1])}</figcaption>'
                             if selected else '<p>No acceptable frame</p>') + '</figure>')
    (output / 'index.html').write_text(
        '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        '<title>Abyss framing comparison</title><style>body{background:#071d2b;color:#eee;'
        'font:16px sans-serif;margin:24px}.grid{display:grid;grid-template-columns:repeat('
        'auto-fit,minmax(280px,1fr));gap:16px}figure{margin:0}img{width:100%;object-fit:contain}'
        'figcaption{overflow-wrap:anywhere;padding:8px}h2{margin-top:40px}</style>'
        f'<h1>Abyss framing comparison{" — SYNTHETIC FIXTURE" if report["fixture"] else ""}</h1>'
        + ('<p><strong>INCOMPLETE: inspect retrieval and model diagnostics before drawing conclusions.</strong></p>'
           if not report['complete'] else '') +
        '<p>Compare the winners and review alternatives for full vent structures, surrounding seafloor, '
        'and framing variety. A different-looking frame is not necessarily a wider view. '
        'These are attributed review thumbnails, not published camera output.</p>'
        f'<p>{html.escape(report["note"])}</p><p>{html.escape(source["attribution"])}<br>'
        f'{html.escape(source["license"])}</p><div class="grid">' + ''.join(winner_cards) +
        '</div>' + ''.join(sections))
    return report
