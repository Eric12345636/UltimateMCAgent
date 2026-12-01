"""subgoal_report/v1 validation."""
from __future__ import annotations

from .subgoal import ContractError, _finite_num, _pos3

REPORT_STATUS = frozenset({'done', 'failed', 'blocked', 'cancelled', 'running'})
REPORT_CODES = frozenset({
    'dead', 'timeout', 'no_progress', 'max_actions',
    'missing_tool', 'missing_ingredients', 'path_not_found', 'unreachable',
    'protected_region', 'api_error', 'missing_precondition',
    'interrupted_severe', 'cancelled',
})


def validate_report(doc):
    if not isinstance(doc, dict):
        raise ContractError('report must be object')
    if doc.get('schema') != 'subgoal_report/v1':
        raise ContractError('schema must be subgoal_report/v1')
    if not isinstance(doc.get('subgoal_id'), str) or not doc['subgoal_id']:
        raise ContractError('subgoal_id required')
    rev = doc.get('rev')
    if not isinstance(rev, int) or isinstance(rev, bool) or rev < 0:
        raise ContractError('rev must be int >= 0')
    status = doc.get('status')
    if status not in REPORT_STATUS:
        raise ContractError(f'invalid status: {status!r}')
    code = doc.get('code')
    if code is not None and code not in REPORT_CODES:
        raise ContractError(f'invalid code: {code!r}')
    if status in {'failed', 'blocked'} and code is None:
        raise ContractError(f'{status} requires non-null code')
    if status == 'done' and code is not None:
        raise ContractError('done report must have code null')
    if 'snapshot' in doc and doc['snapshot'] is not None:
        snap = doc['snapshot']
        if not isinstance(snap, dict):
            raise ContractError('snapshot must be object')
        if 'pos' in snap and not _pos3(snap['pos']):
            raise ContractError('snapshot.pos invalid')
        for k in ('health', 'food'):
            if k in snap and not _finite_num(snap[k]):
                raise ContractError(f'snapshot.{k} invalid')
    return doc
