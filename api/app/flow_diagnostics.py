"""Read-only Huiyan orchestration and result-backed fault localization."""
import json
from collections import Counter
from . import evaluation as ev

STAGES=[
 ('context','上下文与权限','main.py / learning_task.py','验证身份、当前资料、原题作答与历史状态'),
 ('route','任务与科目路由','task_routing.py / assistant_subjects.py','页面任务优先；未知任务分类，限制可检索科目'),
 ('teaching','学习任务图编排','query_planning.py / learning_agent.py','普通课程问答先用 DeepSeek 生成独立检索子问题，按去重后的数量分档；按需核验证据，最多补查一轮'),
 ('recall','独立803混合检索','retrieval.py / course803_search.py','仅本人803课件和教材；BM25＋本地Qwen向量'),
 ('fusion','融合与证据选择','course803_search.py / evidence_budget.py','每路保留强命中、融合候选32条→Xinference Qwen3重排→每查询16条；普通课程每个子问题保留最多5块，跨问题共享原文'),
 ('generation','生成与核验','ai.py / generation_policy.py / query_pipeline.py','显式思考与输出预算；DeepSeek讲解，校验引用编号、目标覆盖和事实方向；检查失败不当作通过'),
 ('persistence','记录与学习记忆','learning_events.py / hindsight_memory.py','完整回答后持久化；偏好/事件独立命名空间')]

def inventory():
    from . import course803
    from .config import settings
    from .learning_agent import VERSION, NODES
    from .generation_policy import POLICIES
    return {'id':'huiyan-learning-flow','version':2,'type':'langgraph+python','agent_version':VERSION,
            'agent_nodes':NODES,'generation_policies':POLICIES,
            'independent_from_zhishu':not settings.legacy_bridge_enabled,'legacy_bridge_enabled':settings.legacy_bridge_enabled,
            'context_selection_enabled':settings.context_selection_enabled,
            'model_first_planning':settings.adaptive_chat,'selective_chat_checks':settings.selective_chat_checks,
            'reranker_configured':settings.rerank.get('enabled') is True,'reranker_model':settings.rerank.get('model'),
            'ragflow_canvas_used':False,'course803_active':course803.active(),
            'stages':[{'id':i,'name':n,'module':m,'behavior':b} for i,n,m,b in STAGES],
            'branches':['阅读选区/当前页直接用授权原页，不必经过向量召回。','消息解读用实际消息正文。',
                        '练习指导/答后辅导承接原题、原答及保存评分，不改成绩。',
                        '出题与评分走assessment/course803生成核验或逐点评分。','阶段回顾只依据实际事件，明确请求时才调用Reflect。'],
            'limits':['803分支的Qwen重排是否执行以请求rerank轨迹为准；启用后服务失败明确报错。普通简单档规划后直接选材。','这是实际代码流程说明，不是可拖拽编辑的RAGFlow画布。',
                      '历史知数外部检索与自动导入桥接默认禁用；旧配置不能使慧研重新连接知数。']}

def diagnose(result):
    issues=[];metrics=result.get('metrics',{});trace=result.get('retrieval_trace',{});gold={e['evidence_id'] for e in result.get('gold_evidence',[])}
    def add(stage,kind,reason,action):issues.append({'stage':stage,'kind':kind,'reason':reason,'action':action})
    if result.get('status')=='error':add('execution','execution_error',str(result.get('error') or result.get('model_error_code') or '执行未完成'),'检查模型调用、结构校验与异常轨迹。')
    if metrics.get('subject_route_match')==0:add('route','route_mismatch','实际科目不符合冻结标准。','核对核心概念、手动分类、分类置信度与资料范围。')
    plan=result.get('task_plan') or trace.get('task_plan',{})
    graph=trace.get('agent_graph',{})
    if graph.get('reason'):
        add('teaching','agent_fallback_or_unverified',graph['reason'],'查看节点耗时与结构错误代码；区分规划降级和证据检查未完成，不当作资料充分。')
    if graph.get('plan',{}).get('repair_count'):
        add('teaching','planner_repaired','规划器曾返回不符合契约的结构，已执行一次格式修复。','展开planning_attempts核对原字段类型、数量、错误与修复结果，不把修复次数当质量通过率。')
    pipeline=trace.get('query_pipeline',{})
    unmet=trace.get('context_budget',{}).get('budget_unmet_goal_ids',[])
    if unmet:
        add('fusion','goal_support_evicted','目标支持集因最终预算未能完整保留：'+str(unmet),
            '查看context_budget.goal_support中的missing_support_ids，优先去掉重复解释，保留各目标必需依据。')
    for retry in trace.get('context_budget',{}).get('retry_retention',[]):
        if not retry.get('retained_ids'):
            add('fusion','retry_not_retained','补查结果没有进入最终上下文：'+str(retry.get('query','')),
                '先判断是否已有替代证据，再核对补查候选与最终目标支持，不能仅凭已补查宣称充分。')
    audit=result.get('answer_coverage') or result.get('context',{}).get('answer_coverage',{})
    if audit.get('status')=='unavailable':
        add('generation','answer_audit_unavailable','回答检查未完成：'+str(audit.get('reason','unknown')),
            '查看受限格式修复attempts与模型错误，不把传输完成当作内容核验通过。')
    if audit.get('fact_audit',{}).get('issues'):
        add('generation','answer_fact_conflict','自动检查发现原回答与引用原文冲突；更正记录已单独保留。',
            '逐项核对answer_quote、source_quote和source_number，自动更正仍需抽样人工复核。')
    if audit.get('fact_audit',{}).get('status')=='insufficient_support':
        add('generation','answer_fact_support_uncertain','高风险陈述存在原文支持不足，未判定为通过。',
            '查看risk_checks定位具体表述，补原文或人工复核；不将资料不足自动当作事实相反。')
    if pipeline.get('uncovered_request_warnings'):
        add('teaching','unverified_original_requirements','原问遗漏项的原句绑定或数量校验未完成；已有目标检查结果单独保留。','查看uncovered_request_warnings，核对原问覆盖；不能把最终上下文检查成功视为全部原问要求已确认。')
    if metrics.get('reranker_available')==0:
        add('fusion','reranker_unavailable','本轮需要的重排调用未完成。','查看Xinference模型列表、启动加载记录、服务HTTP状态和rerank候选索引校验。')
    if metrics.get('agent_strategy_match')==0:
        add('teaching','learning_strategy_mismatch','实际学习查询分支不符合独立标注。','检查学习任务识别与快路径条件，不只看学科是否分类正确。')
    if metrics.get('learning_task_match')==0:
        add('teaching','learning_task_mismatch','教学任务不符合独立标注。','核对学生需要体系、比较、定义还是追问；检查否定和目标是否被关键词覆盖。')
    if plan.get('tasks')==['clarify'] and plan.get('rewrite') in {'user_history_anchor','learning_task_anchor'} and not result.get('evidence'):
        add('route','clarify_after_resolution','已补回真实历史主语，但仍以澄清分支跳过检索。','解析主语后恢复明确任务，再决定检索；检查知识追问依据到位率。')
    if trace.get('dense_status')=='failed':add('recall','embedding_failed','向量调用失败：'+str(trace.get('dense_error')),'检查嵌入服务与超时；只读探针复现。')
    def pool_ids(t):
        found={x for rows in t.get('candidate_rankings',t.get('rankings',{})).values() for x in rows}
        for sub in t.get('query_pipeline',{}).get('subquestions',[]):
            found.update(pool_ids(sub.get('retrieval',{})))
            found.update(pool_ids(sub.get('retry',{}).get('trace',{})))
        for attempt in t.get('query_pipeline',{}).get('retrieval_attempts',[]):found.update(pool_ids(attempt.get('trace',{})))
        return found
    final=set(trace.get('rankings',{}).get('rrf',[]))
    if gold and final and not gold.issubset(final):
        pool=pool_ids(trace)
        kind='fusion_cutoff' if gold.issubset(pool) else 'candidate_miss_or_alternative'
        reason='标注原页在候选池中但未全部进入最终上下文。' if kind=='fusion_cutoff' else '未见全部标注原页；旧批次仅留前20名，不能断言完整候选漏检。'
        add('fusion' if kind=='fusion_cutoff' else 'recall',kind,reason,'先核对替代证据，再检查查询、页块及排序；不自动扩充gold。')
    if metrics.get('judge_quote_validity') is not None and metrics['judge_quote_validity']<1:add('measurement','unbound_judge_quote','评审摘录不能定位，部分质量指标无效。','复核摘录或重评；不把计量失败算模型漏答。')
    if metrics.get('judge_point_coverage') is not None and metrics['judge_point_coverage']<1:add('generation','point_gap','要点覆盖未满，可能包括题干未要求的参考点。','逐点核对必要性、实际证据和答案。')
    if metrics.get('judge_claim_support') is not None and metrics['judge_claim_support']<1:add('generation','unsupported_claim','存在自动判定不受支持的断言。','核对事实原句、引用页和推导边界。')
    if metrics.get('judge_task_pass')==0:add('generation','task_failed',str(result.get('judge',{}).get('reason','任务未通过')),'与原文复核，区分真实错误、标准问题和评审错误。')
    return issues

def report(rid=None):
    snapshot=ev.directory()/'iteration-report.json'
    iteration=json.loads(snapshot.read_text(encoding='utf8')) if snapshot.exists() else None
    with ev.connect() as db:
        row=db.execute('SELECT * FROM runs WHERE id=?',(rid,)).fetchone() if rid else db.execute("SELECT * FROM runs WHERE status='complete' AND json_extract(config,'$.suite')='full' AND json_array_length(json_extract(config,'$.case_ids'))=0 ORDER BY created DESC LIMIT 1").fetchone()
        if not row:return {'flow':inventory(),'iteration':iteration,'run':None,'issues':[],'notice':'没有完整批次。'}
        results=[json.loads(r[0]) for r in db.execute('SELECT data FROM results WHERE run_id=?',(row['id'],))]
        issues=[{'case_id':r['case_id'],'question':r.get('question',''),'feature':r.get('feature'),**item} for r in results for item in diagnose(r)]
        frozen=ev.directory()/'workspaces'/row['id']/'dataset.json'
        dataset=json.loads(frozen.read_text(encoding='utf8')) if frozen.exists() else ev.cases()
        splits={c['id']:c.get('split','unknown') for c in dataset['cases']}
        by_id={c['id']:c for c in dataset['cases']}
        for result in results:
            if result['case_id'] in by_id:result['metrics'].update(ev.behavioral_metrics(by_id[result['case_id']],result))
        return {'flow':inventory(),'iteration':iteration,'run':{'id':row['id'],'status':row['status'],'config':json.loads(row['config'])},
                'summary':ev.summarize(results),'splits':{s:ev.summarize([r for r in results if splits.get(r['case_id'])==s]) for s in ('development','holdout')},
                'counts':dict(Counter(i['stage'] for i in issues)),'issues':issues,
                'notice':'自动定位线索不等于已证实根因。旧批次保留原口径，不同评测版本不可直接相减；没有人工标签不表示人工验收通过。'}
