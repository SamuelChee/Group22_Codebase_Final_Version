"""Prepare or run a versioned approved development set, never held-out data."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from support import evaluation, model_settings, store, versioned_kb


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--questions', type=Path, required=True)
    parser.add_argument('--labels', type=Path, required=True)
    parser.add_argument('--approval', type=Path)
    parser.add_argument('--bundle-root', type=Path)
    parser.add_argument('--bundle-version')
    parser.add_argument('--output-dir', type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--dry-run', action='store_true')
    mode.add_argument('--run', action='store_true')
    parser.add_argument('--authorize-provider', choices=('ollama', 'openai'))
    parser.add_argument('--authorize-model')
    args = parser.parse_args()
    if args.output_dir.exists():
        raise FileExistsError('Refusing to overwrite an existing complete or partial development run.')
    if bool(args.bundle_root) != bool(args.bundle_version):
        parser.error('--bundle-root and --bundle-version must be supplied together.')
    bundle = (versioned_kb.open_bundle(args.bundle_version, root=args.bundle_root)
              if args.bundle_root else None)
    inputs = evaluation.load_inputs(args.questions, args.labels, approval_path=args.approval,
                                    require_approval=args.run, bundle=bundle)
    from dotenv import load_dotenv

    load_dotenv(store.ROOT / '.env', override=False)
    # Evaluation evidence is written locally, never to an inherited tracing backend.
    os.environ.update(LANGSMITH_TRACING='false', LANGCHAIN_TRACING_V2='false',
                      OBSERVABILITY_PROVIDER='none')
    values = model_settings.get()
    config = evaluation.RunConfig()
    if args.dry_run:
        manifest = evaluation.dry_run(inputs, config, values, args.output_dir)
        print(json.dumps({'state': 'dry_run_prepared', 'model_calls': 0, 'retrieval_calls': 0,
                          'question_set_sha256': inputs.question_hash,
                          'label_set_sha256': inputs.label_hash,
                          'human_approval': manifest['human_approval'],
                          'planned_attempts': len(manifest['schedule'])}, indent=2))
        return
    settings = model_settings.chat(values)
    if (settings['provider'] != args.authorize_provider or settings['model'] != args.authorize_model):
        raise ValueError('Live run requires explicit authorization of the configured provider and exact model.')
    summary = asyncio.run(evaluation.run_live(inputs, config, values, args.output_dir))
    print(json.dumps(summary, indent=2))
    if summary['state'] != 'completed':
        raise SystemExit(1)


if __name__ == '__main__':
    main()
