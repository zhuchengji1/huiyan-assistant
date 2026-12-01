/** Display taxonomy only: never changes stored scores or their denominators. */
export const METRIC_GROUPS = [
  {id:'retrieval',title:'检索质量',question:'有没有找到对的资料？',description:'检查科目路由、向量候选、原页召回与排序。检索命中不等于答案正确；独立组件探针不混入实际请求指标。'},
  {id:'answer',title:'回答质量',question:'有没有答对、讲清并有依据？',description:'检查AI任务通过、要点覆盖、断言支持、引用范围与判分区间。包含问答、摘要、出题和评分；自动评审与人工核验分开。'},
  {id:'platform',title:'平台功能',question:'各项功能是否按约定工作？',description:'检查功能契约、OCR原文与数字保留、评分结构以及辅导不改分。功能通过不代表回答正确；引用拦截激活率只用于诊断，不是越高越好。'},
  {id:'operation',title:'运行效率与异常',question:'能否完成，耗时多久？',description:'查看业务完成率、执行异常与P50/P95耗时。独立测试和线上真实请求分开，回答完成不等于答对。'},
  {id:'evaluation',title:'评测有效性',question:'这些测量结果是否可信？',description:'检查自动评审覆盖与摘录可定位性。独立探针只验证组件，不能替代实际对话；缺数据不补零，评审成功不等于答案正确。'},
] as const;

export type MetricGroup = typeof METRIC_GROUPS[number]['id'];
const groups:Record<string,MetricGroup> = {
  final_goal_support:'retrieval',full_context_gold_recall:'retrieval',planner_repair_activated:'operation',
  agent_strategy_match:'retrieval',learning_task_match:'retrieval',agent_plan_valid:'operation',agent_coverage_checked:'operation',answer_body_present:'operation',answer_no_output_limit:'operation',
  subject_route_match:'retrieval',knowledge_history_evidence_present:'retrieval',dense_available:'retrieval',reranker_available:'retrieval',
  citation_range_valid:'answer',judge_task_pass:'answer',judge_point_coverage:'answer',judge_claim_support:'answer',grading_in_expected_range:'answer',
  citation_guard_activated:'platform',grading_point_labels:'platform',grading_weights_valid:'platform',ocr_numbers_preserved:'platform',ocr_raw_preserved:'platform',functional_pass_rate:'platform',tutoring_grade_unchanged:'platform',
  business_completion:'operation',transport_complete:'operation',
  judge_coverage:'evaluation',judge_quote_validity:'evaluation',
};

export function metricGroup(key:string):MetricGroup|'unclassified'{
  if(key.startsWith('probe_'))return 'evaluation';
  if(/^(bm25|dense|rrf|rerank|context)_(hit_at_6|recall_at_6|mrr_at_6|ndcg_at_6)$/.test(key))return 'retrieval';
  return groups[key]||'unclassified';
}

export function metricHint(key:string):string{
  if(key.startsWith('probe_'))return '独立运行组件所得，不是这条对话实际使用的检索结果。';
  if(key.endsWith('_recall_at_6'))return '前6条命中冻结标注原页的比例；未命中该页时，还需核对是否有有效替代依据。';
  if(key.endsWith('_hit_at_6'))return '前6条是否至少命中一条已标注原页，不衡量全部必要内容是否齐全。';
  if(key.endsWith('_mrr_at_6'))return '第一条已标注相关原页排得越靠前，指标越高。';
  if(key.endsWith('_ndcg_at_6'))return '按已标注原页衡量前6条的排序；不是教师对所有候选的完整相关性判断。';
  return ({
    reranker_available:'实际执行检索中，Xinference返回完整合法排序结果的比例；不是相关性正确率。',
    final_goal_support:'基于最终实际上下文的模型充分性检查；不等于教师核验。缺少核验结果时不补满分。',
    full_context_gold_recall:'全部实际上下文命中已标注原页的比例；与固定前6条的Recall@6分开，有效替代证据仍需复核。',
    planner_repair_activated:'规划器触发一次格式修复的比例，用于诊断；不是越高越好的通过率。',
    agent_strategy_match:'实际执行的查询策略与预先标注的可接受策略比较；不是模型自述是否合理。',
    learning_task_match:'比较教学任务与独立标注，如概念解释、比较、定义；与科目分类分开。',
    agent_plan_valid:'规划器返回有效结构且未降级原问的比例，不表示规划内容正确。',
    agent_coverage_checked:'变换查询中完成结构及来源绑定检查的比例，不表示所有资料充分。',
    answer_body_present:'实际保存了非空回答正文的比例；错误提示不算正文，部分正文不代表任务完成。',
    answer_no_output_limit:'未以output_limit结束的比例；仍需同时检查完成率、正文与回答质量。',
    dense_available:'实际适用的向量检索请求中，返回非空候选的比例；不代表候选内容相关。',
    judge_task_pass:'仅统计取得有效自动判定的AI任务；执行与评审失败请同时查看完成率和评审覆盖。',
    judge_point_coverage:'仅核验本题要求的参考要点，不把额外解释自动设为必答项。',
    judge_claim_support:'自动评审答案中的断言是否有资料支持；不等于教师人工确认。',
    citation_range_valid:'只确认引用编号在实际来源范围内；内容是否支持结论另看断言支持。',
    functional_pass_rate:'一次功能测试批次内检查项的通过比例；n为有结果的批次记录数，实际检查项数另列。',
    citation_guard_activated:'防护是否触发；可能是正确拦截，也可能误拦，不能作为越高越好的通过率。',
    knowledge_history_evidence_present:'已知需要课程资料的历史追问是否实际取得依据。',
    judge_coverage:'AI任务中取得有效自动判定的比例；未完成执行和评审失败都不能隐藏。',
    judge_quote_validity:'评审摘录是否能定位到冻结答案；这是测量有效性，不是学生答案正确性。',
    business_completion:'所有适用AI任务中的业务完成比例，保留执行失败。',
    transport_complete:'单条任务的执行是否完整；不判断内容正确性。',
  } as Record<string,string>)[key]||'';
}
