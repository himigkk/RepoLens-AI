"""Explicit public GitHub comparison inputs. No Git processes, checkout or code execution."""
from __future__ import annotations

import json
import re
from pathlib import Path
import httpx

from . import __version__
from .change_guard import Snapshot, local_snapshot, MAX_CHECKS
from .indexer import github_slug, bounded, archive_files, MAX_ARCHIVE

SHA = re.compile(r'[0-9a-fA-F]{40}')
PR = re.compile(r'(https://github\.com/[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100})/pull/([1-9][0-9]{0,9})/?')
MAX_API_BYTES=5_000_000


class GitHubRateLimit(ValueError):
    """Categorical API quota failure; never expose response text or retry blindly."""


RATE_LIMIT_MESSAGE='Public GitHub API rate limit reached. Try later or compare two exact public commit SHAs or local folders.' 


def commit_sha(value):
    if not isinstance(value,str) or not SHA.fullmatch(value):
        raise ValueError('Enter an exact 40-character Git commit SHA.')
    return value.lower()


def _slug(value):
    if not isinstance(value,str):raise ValueError('Invalid GitHub repository.')
    return github_slug('https://github.com/'+value)


def _client():
    # Same fixed public hosts as explicit existing GitHub import. Do not
    # follow redirects or pass credentials. No arbitrary URL from metadata.
    return httpx.Client(timeout=httpx.Timeout(30,connect=10),follow_redirects=False,trust_env=True,
                        headers={'User-Agent':'RepoLens-AI/'+__version__,'Accept':'application/vnd.github+json'})


def _json(client,path,params=None):
    raw=bytearray()
    with client.stream('GET','https://api.github.com'+path,params=params) as response:
        if response.status_code==429 or (response.status_code==403 and
                (response.headers.get('x-ratelimit-remaining')=='0' or response.headers.get('retry-after'))):
            raise GitHubRateLimit(RATE_LIMIT_MESSAGE)
        response.raise_for_status()
        for block in response.iter_bytes():
            if len(raw)+len(block)>MAX_API_BYTES:raise ValueError('GitHub API response exceeds the comparison limit.')
            raw.extend(block)
    data=json.loads(raw)
    if not isinstance(data,dict):raise ValueError('GitHub returned an invalid response.')
    return data


def github_snapshot(client,slug,sha,label):
    slug=_slug(slug);sha=commit_sha(sha)
    raw=bytearray()
    with client.stream('GET',f'https://codeload.github.com/{slug}/zip/{sha}') as response:
        response.raise_for_status()
        for block in response.iter_bytes():
            if len(raw)+len(block)>MAX_ARCHIVE:raise ValueError('GitHub archive exceeds the 35 MB limit.')
            raw.extend(block)
    report={}
    files=dict(bounded(archive_files(bytes(raw),report=report)))
    return Snapshot(files,label,report.get('excluded_count',0),report.get('excluded',[]),commit=sha)


def checks_for(client,slug,sha):
    """Report public check-run metadata, not claims about individual tests."""
    slug=_slug(slug);sha=commit_sha(sha)
    try:
        data=_json(client,f'/repos/{slug}/commits/{sha}/check-runs',{'per_page':MAX_CHECKS,'filter':'latest'})
    except GitHubRateLimit:
        return {'status':'unavailable','checks':[],'head_sha':sha,
                'note':'Public GitHub API rate limit reached. Retry later; pinned source comparison remains available.'}
    except (httpx.HTTPError,ValueError,TypeError):
        return {'status':'unavailable','checks':[],'head_sha':sha,'note':'Public GitHub check results unavailable.'}
    records=data.get('check_runs')
    if not isinstance(records,list):
        return {'status':'unavailable','checks':[],'head_sha':sha}
    from .privacy import contains_secret
    checks=[]
    conclusions={'success','failure','neutral','cancelled','skipped','timed_out','action_required','stale','startup_failure'}
    statuses={'queued','in_progress','completed','requested','waiting','pending'}
    for item in records[:MAX_CHECKS]:
        if not isinstance(item,dict) or item.get('head_sha')!=sha:continue
        name=item.get('name')
        if not isinstance(name,str):continue
        if contains_secret(name) or any(ord(c)<32 for c in name):name='Redacted check name'
        check={'name':name[:160],'status':item.get('status') if isinstance(item.get('status'),str) and item.get('status') in statuses else 'unknown',
               'conclusion':item.get('conclusion') if isinstance(item.get('conclusion'),str) and item.get('conclusion') in conclusions else None}
        if type(item.get('id')) is int and item['id']>0:check['id']=item['id']
        timestamp=item.get('completed_at')
        if isinstance(timestamp,str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z',timestamp):check['completed_at']=timestamp
        checks.append(check)
    total=data.get('total_count')
    truncated=isinstance(total,int) and total>len(records)
    return {'status':'reported by GitHub' if checks else 'no matching public checks','checks':checks,'head_sha':sha,
            'truncated':truncated,'note':'Check-run conclusions are reported for the exact head commit; reruns may repeat job names. Not proof of individual test coverage.'}


def compare_commits(url,before_sha,after_sha,include_checks=False):
    slug=github_slug(url);before_sha=commit_sha(before_sha);after_sha=commit_sha(after_sha)
    with _client() as client:
        before=github_snapshot(client,slug,before_sha,'GitHub before')
        after=github_snapshot(client,slug,after_sha,'GitHub after')
        ci=checks_for(client,slug,after_sha) if include_checks else None
    return before,after,ci,{'kind':'commits','repository':slug}


def compare_pr(url,include_checks=False):
    match=PR.fullmatch(url.strip())
    if not match:raise ValueError('Use a public HTTPS GitHub pull request URL.')
    slug=github_slug(match.group(1));number=int(match.group(2))
    with _client() as client:
        pr=_json(client,f'/repos/{slug}/pulls/{number}')
        base=pr.get('base');head=pr.get('head')
        if not isinstance(base,dict) or not isinstance(head,dict) or pr.get('number')!=number:
            raise ValueError('GitHub pull request metadata is incomplete.')
        base_repo=base.get('repo');head_repo=head.get('repo')
        if (not isinstance(base_repo,dict) or not isinstance(head_repo,dict)
            or base_repo.get('private') is not False or head_repo.get('private') is not False
            or _slug(base_repo.get('full_name')).lower()!=slug.lower()):
            raise ValueError('Both pull request repositories must be available publicly.')
        head_slug=_slug(head_repo.get('full_name'))
        base_sha=commit_sha(base.get('sha'));head_sha=commit_sha(head.get('sha'))
        # GitHub PR files-changed view uses merge-base-to-head (three dots).
        # Fail explicitly if the merge base is unavailable; don't silently compare
        # with the current base tip and call it the actual PR diff.
        comparison=_json(client,f'/repos/{slug}/compare/{base_sha}...{head_sha}',{'per_page':1})
        merge_base=comparison.get('merge_base_commit')
        if not isinstance(merge_base,dict):
            raise ValueError('GitHub did not provide the PR merge base. Compare two exact commits instead.')
        merge_sha=commit_sha(merge_base.get('sha'))
        before=github_snapshot(client,slug,merge_sha,'GitHub PR merge base')
        after=github_snapshot(client,head_slug,head_sha,'GitHub PR head')
        ci=checks_for(client,slug,head_sha) if include_checks else None
    return before,after,ci,{'kind':'pull request','repository':slug,'number':number,'base_tip':base_sha,'merge_base':merge_sha,'head':head_sha}


def demo_pair():
    root=Path(__file__).resolve().parents[1]/'examples'/'change_guard'
    return local_snapshot(root/'before','TaskFlow before'),local_snapshot(root/'after','TaskFlow after')
