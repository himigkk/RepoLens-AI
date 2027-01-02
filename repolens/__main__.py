"""Start the local application or run a model-free maintainer review."""
import argparse
import json
import sys
from pathlib import Path

from . import __version__


def main(argv=None):
    parser = argparse.ArgumentParser(description='RepoLens AI local code intelligence')
    parser.add_argument('--version', action='version', version=__version__)
    commands = parser.add_subparsers(dest='command')
    review = commands.add_parser('review', help='Review a local directory without a server or model.')
    review.add_argument('directory', type=Path)
    review.add_argument('--format', choices=['markdown', 'json'], default='markdown')
    review.add_argument('--fail-on', choices=['never', 'error', 'warning'], default='never',
                        help='Optional nonzero exit on findings; default reports without failing.')
    impact = commands.add_parser('impact', help='Compare two local source folders without indexing, models or running code.')
    impact.add_argument('before',type=Path)
    impact.add_argument('after',type=Path)
    impact.add_argument('--format',choices=['markdown','json'],default='markdown')
    gate = commands.add_parser('gate', help='Evaluate a count-only review policy on two screened local folders.')
    gate.add_argument('before',type=Path)
    gate.add_argument('after',type=Path)
    gate.add_argument('--profile',choices=['standard','strict'],default='standard')
    gate.add_argument('--format',choices=['markdown','json'],default='markdown')
    gate.add_argument('--enforce',action='store_true',help='Exit 1 when an active threshold is exceeded; advisory by default.')
    atlas = commands.add_parser('atlas',help='Map static cross-file relationships in a screened local directory.')
    atlas.add_argument('directory',type=Path)
    atlas.add_argument('--format',choices=['markdown','json'],default='markdown')
    args = parser.parse_args(argv)
    if args.command is None:
        import uvicorn
        uvicorn.run('repolens.main:app', host='127.0.0.1', port=8765)
        return 0
    if args.command=='atlas':
        from .atlas import atlas_isolated,markdown_atlas
        from .change_guard import local_snapshot
        try:
            result=atlas_isolated(local_snapshot(args.directory,'Atlas folder'))
        except (OSError,ValueError,RuntimeError,RecursionError):
            print('RepoLens could not complete the screened architecture analysis.',file=sys.stderr)
            return 2
        if args.format=='json':print(json.dumps(result,ensure_ascii=True,indent=2))
        else:
            text=markdown_atlas(result)
            if getattr(sys.stdout,'buffer',None) is not None:sys.stdout.buffer.write(text.encode('utf-8'))
            else:print(text,end='')
        return 0
    if args.command in {'impact','gate'}:
        from .change_guard import compare_isolated, local_snapshot, markdown_passport, metadata_report
        try:
            result=compare_isolated(local_snapshot(args.before,'Before folder'),local_snapshot(args.after,'After folder'))
            result['context']={'kind':'folders'}
        except (OSError,ValueError,RuntimeError,RecursionError):
            print('RepoLens could not complete the screened folder comparison.',file=sys.stderr)
            return 2
        if args.command=='gate':
            from .review_gate import evaluate, markdown
            gate_report=evaluate(result,args.profile)
            if args.format=='json':
                print(json.dumps(gate_report,ensure_ascii=True,indent=2))
            else:
                message=markdown(gate_report)
                if getattr(sys.stdout,'buffer',None) is not None:sys.stdout.buffer.write(message.encode('utf-8'))
                else:print(message,end='')
            return 1 if args.enforce and gate_report['status']=='review-needed' else 0
        if args.format=='json':
            print(json.dumps(metadata_report(result),ensure_ascii=True,indent=2))
        else:
            text=markdown_passport(result)
            if getattr(sys.stdout,'buffer',None) is not None:sys.stdout.buffer.write(text.encode('utf-8'))
            else:print(text,end='')
        # Candidate findings are advisory, never an automatic merge verdict.
        return 0
    from .indexer import bounded, local_files
    from .review import summarize, markdown_report
    try:
        # The CLI consumes the same bounded, read-only ingestion policy as the app.
        privacy = {}
        report = summarize(bounded(local_files(args.directory, report=privacy)))
        report['excluded_count'] = privacy.get('excluded_count', 0)
    except (OSError, ValueError, RuntimeError) as exc:
        # Avoid echoing raw paths or contents from a failed scan.
        print('RepoLens could not complete the local scan. Check the directory, permissions and size limits.', file=sys.stderr)
        return 2
    if args.format == 'json':
        # No excluded paths, raw excerpts or absolute paths in this export.
        print(json.dumps({'version': __version__, **report}, ensure_ascii=True, indent=2))
    else:
        # Windows terminals can have a non-UTF-8 stdout encoding.
        text = markdown_report(report)
        if getattr(sys.stdout, 'buffer', None) is not None:
            sys.stdout.buffer.write(text.encode('utf-8'))
        else:
            print(text, end='')
    severities = report['severity_counts']
    if args.fail_on == 'warning' and report['findings_total']:
        return 1
    if args.fail_on == 'error' and severities.get('error', 0):
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
