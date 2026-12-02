"""Compare current video selection with broader coverage, without publishing."""
import argparse
import json
from pathlib import Path
from abyss.adapters import discover_many
from abyss.comparison import compare
from abyss.preferences import load_model
from abyss.registry import eligible, load


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--registry', default='sources.json')
    parser.add_argument('--source', default='ooi-axial')
    parser.add_argument('--output', required=True, help='New directory for this comparison')
    parser.add_argument('--recordings', type=int, default=3)
    parser.add_argument('--max-bytes', type=int, default=96 * 1024 * 1024,
                        help='Byte cap PER strategy; two strategies use at most twice this cap')
    parser.add_argument('--candidates', type=int, default=10)
    parser.add_argument('--coarse-candidates', type=int, default=6)
    parser.add_argument('--refine-candidates', type=int, default=6)
    parser.add_argument('--refine-windows', type=int, default=3)
    parser.add_argument('--interval', type=float, default=60)
    parser.add_argument('--preference-model', help='Use the same saved model for both strategies')
    parser.add_argument('--state', type=Path, help='Read-only source state JSON for production novelty history')
    parser.add_argument('--local-video', help='Explicit synthetic fixture mode; not real-camera validation')
    args = parser.parse_args()
    sources = [s for s in load(args.registry) if s['id'] == args.source]
    if not sources or not eligible(sources[0]):
        parser.error('Choose an eligible source')
    source = sources[0]
    if source['adapter'] == 'ooi_image_directory':
        parser.error('Framing comparison requires video, not a fixed still camera')
    if args.preference_model and not load_model(args.preference_model):
        parser.error('Requested preference model is not ready or valid')
    if not 1 <= args.recordings <= 12 or args.max_bytes <= 0:
        parser.error('Invalid recording count or byte budget')
    if args.local_video and not source.get('fixture'):
        parser.error('Local comparison requires an explicit fixture source registry')
    history = json.loads(args.state.read_text()).get('history', []) if args.state else []
    recordings = ([{'url': 'local-fixture', 'recorded_at': None}] if args.local_video
                  else discover_many(source, limit=args.recordings))
    report = compare(source, recordings, args.output, args, history)
    print(json.dumps({'complete': report['complete'], 'fixture': report['fixture'],
                      'report': str(Path(args.output) / 'index.html')}))
    if not report['complete']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
