"""Explicit completion policies; no inference that a token budget is visible text."""
from contextlib import contextmanager
from contextvars import ContextVar

current = ContextVar('huiyan_generation_policy', default=None)
POLICIES = {
    'simple_knowledge': {'max_tokens': 1024, 'thinking': {'type': 'disabled'}},
    'knowledge': {'max_tokens': 4096, 'thinking': {'type': 'disabled'}},
    'extreme_knowledge': {'max_tokens': 8192, 'thinking': {'type': 'disabled'}},
    'calculation': {'max_tokens': 16384, 'thinking': {'type': 'enabled'}, 'reasoning_effort': 'low'},
}


def select(context):
    kind = context.get('teaching_plan', {}).get('type')
    name = 'calculation' if kind == 'calculation' else 'knowledge'
    policy=context.get('chat_policy',{})
    if name == 'knowledge' and policy.get('level') == 'extreme':
        name = 'extreme_knowledge'
    elif name == 'knowledge' and policy.get('level') == 'simple' and not policy.get('planning_degraded') and context.get('style')!='detailed' and not context.get('expanded_answer'):
        name = 'simple_knowledge'
    return {'name': name, **POLICIES[name]}


@contextmanager
def use(context):
    token = current.set(select(context))
    try: yield
    finally: current.reset(token)


def parameters(model, json_output=False, feature=''):
    if json_output:
        limit = 1536 if feature=='compact_query_planning' else 2048 if feature in ('learning_agent', 'candidate_evidence_check', 'final_evidence_check', 'subquestion_retrieval', 'answer_coverage', 'focused_answer_audit') else 4096
        value = {'max_tokens': limit, 'thinking': {'type': 'disabled'}}
    else: value = current.get() or POLICIES['knowledge']
    # Keep non-DeepSeek/vision endpoints compatible; no unsolicited model rename.
    return {k: v for k, v in value.items() if k != 'name' and (k == 'max_tokens' or model.startswith('deepseek'))}
