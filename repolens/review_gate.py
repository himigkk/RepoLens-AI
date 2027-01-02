"""Count-only, deterministic maintainer policy evaluation.

No commands, model requests, database, file contents, source paths or arbitrary
configuration are consumed here. A threshold not exceeded is NOT merge approval.
"""
from __future__ import annotations

SCHEMA_VERSION = 1
PROFILES = ('standard', 'strict')
# Stable public rule IDs; new IDs require a new documented schema/policy version.
RULES = (
    ('call-binding', 'Supported Python call-binding candidates', 'standard'),
    ('syntax-regression', 'Newly detected parser syntax errors', 'standard'),
    ('unknown-impact', 'Changed files with unknown impact', 'strict'),
    ('partial-analysis', 'Analysis or display limits reached', 'strict'),
    ('scope-changed', 'Screened exclusion scope differs', 'strict'),
    ('scope-uncertain', 'Screened exclusion scope cannot be fully compared', 'strict'),
    ('test-candidate-gap', 'Changed supported code without a current test candidate', 'strict'),
    ('empty-snapshot', 'At least one snapshot contains no eligible text', 'standard'),
)


def evaluate(report: dict, profile: str = 'standard') -> dict:
    """Evaluate one captured comparison. Only fixed labels and numeric counts."""
    if profile not in PROFILES:
        raise ValueError('Unknown review policy profile.')
    s = report['summary']
    values = {
        'call-binding': s['contract_mismatches'],
        'syntax-regression': s['new_syntax_errors'],
        'unknown-impact': s['unknown_changed_files'],
        'partial-analysis': int(s['limited']),
        'scope-changed': int(s['scope_changed']),
        'scope-uncertain': int(s['scope_uncertain']),
        'test-candidate-gap': int(s['changed_code_files'] > 0 and s['current_test_candidates'] == 0),
        'empty-snapshot': int(report['before']['files'] == 0 or report['after']['files'] == 0),
    }
    rules = []
    for id, label, level in RULES:
        count = values[id]
        active = profile == 'strict' or level == 'standard'
        rules.append({'id': id, 'label': label, 'count': count, 'active': active,
                      'status': 'review-needed' if active and count else
                                'advisory' if count else 'not-detected'})
    return {
        'schema_version': SCHEMA_VERSION,
        'version': report['version'],
        'profile': profile,
        'status': 'review-needed' if any(r['status']=='review-needed' for r in rules) else 'no-threshold-exceeded',
        'rules': rules,
        'scope': {'before_files': report['before']['files'], 'after_files': report['after']['files'],
                  'before_excluded_entries': report['before']['excluded_count'],
                  'after_excluded_entries': report['after']['excluded_count'],
                  'changed_files': s['changed_files'], 'current_test_candidates': s['current_test_candidates']},
        'repository_code_executed': False,
        'runtime_or_merge_safety_established': False,
    }


def markdown(report: dict) -> str:
    lines = ['# RepoLens AI — Review Gate', '', f'- Version: {report["version"]}',
             f'- Policy: {report["profile"]}', f'- Threshold result: **{report["status"]}**',
             '- Runtime/merge safety: **not established**', '- Repository code executed: **no**',
             '', '| Signal | Count | Policy status |', '|---|---:|---|']
    for rule in report['rules']:
        lines.append(f'| {rule["label"]} | {rule["count"]} | {rule["status"]} |')
    lines.extend(['', 'This count-only report contains no paths, symbols, fingerprints, or source excerpts.',
                  'A zero count does not prove correctness, test coverage, or runtime safety. '
                  'Use Change Guard for local details; inspect before sharing.', ''])
    return '\n'.join(lines)
