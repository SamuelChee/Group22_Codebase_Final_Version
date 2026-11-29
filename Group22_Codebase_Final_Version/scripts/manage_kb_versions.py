"""Build, activate, roll back, or inspect isolated complete knowledge bundles."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from support import versioned_kb as kb


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=kb.ROOT)
    commands = parser.add_subparsers(dest='command', required=True)
    build = commands.add_parser('build')
    build.add_argument('--corpus', type=Path, required=True)
    build.add_argument('--database', type=Path, required=True)
    build.add_argument('--smoke-query', required=True)
    build.add_argument('--expected-chunk', required=True)
    rechunk = commands.add_parser('rechunk', help='Build a new version from retained documents with new chunking.')
    rechunk.add_argument('--source-version', required=True)
    rechunk.add_argument('--version', required=True)
    rechunk.add_argument('--chunk-size', type=int)
    rechunk.add_argument('--chunk-overlap', type=int)
    rechunk.add_argument('--smoke-query', required=True)
    rechunk.add_argument('--expected-chunk', required=True)
    activate = commands.add_parser('activate', help='Activate a complete version; selecting an older one is rollback.')
    activate.add_argument('version')
    commands.add_parser('status')
    inspect = commands.add_parser('inspect')
    inspect.add_argument('--query', required=True)
    inspect.add_argument('--retriever', choices=('dense', 'hybrid', 'bm25'), required=True)
    args = parser.parse_args()
    if args.command == 'build':
        bundle = kb.build(args.corpus, args.database, root=args.root,
                          smoke_query=args.smoke_query, expected_chunk=args.expected_chunk)
    elif args.command == 'rechunk':
        from support import enhanced_settings
        settings = enhanced_settings.chunking()
        bundle = kb.rechunk(
            args.source_version, args.version,
            chunk_size=args.chunk_size if args.chunk_size is not None else settings['chunk_size'],
            chunk_overlap=args.chunk_overlap if args.chunk_overlap is not None else settings['chunk_overlap'],
            root=args.root, smoke_query=args.smoke_query, expected_chunk=args.expected_chunk)
    elif args.command == 'activate':
        bundle = kb.activate(args.version, root=args.root)
    else:
        bundle = kb.resolve_active(root=args.root)
    if bundle is None:
        raise RuntimeError('No active bundle.')
    output = {'version': bundle.version, 'manifest_hash': bundle.manifest_hash,
              'directory': str(bundle.directory)}
    if args.command == 'inspect':
        snapshot, rows = kb.search(bundle, args.query, args.retriever)
        output.update(corpus_hash=snapshot['corpus_hash'], results=rows)
    print(json.dumps(output, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    main()
