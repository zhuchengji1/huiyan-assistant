"""Generation-only semantic context. Operational traces stay on the server."""
def pick(value, keys):
    return {k:value[k] for k in keys if k in value} if isinstance(value,dict) else {}


def compact(question, context, evidence):
    # Explicit public semantic fields, not a blacklist of arbitrary new state.
    keys=('kind','mode','today','subject','subject_label','allowed_subjects','cross_subject',
          'subject_materials_missing','excluded_reference_count','document_id','version',
          'physical_page','block_id','region','reading_scope','selected_text','selected_notes',
          'note_review','followup_excerpt','prompt_files','practice_task','news_items',
          'learning_context','linked_learning_tasks','learning_events','learning_review','question_types')
    result=pick(context,keys)
    memory=context.get('learning_memory',{})
    if memory:
        result['learning_memory']=pick(memory,('preferences','notes'))
        facts=memory.get('hindsight',{}).get('facts')
        if facts:result['learning_memory']['recalled_facts']=facts
    if context.get('event_memory',{}).get('facts'):
        result['event_memory']={'facts':context['event_memory']['facts']}
    task=pick(context.get('task_plan'),('tasks','retrieval_query','topic_changed'))
    if task.get('retrieval_query')==question:task.pop('retrieval_query')
    if task:result['task_plan']=task
    teaching=pick(context.get('teaching_plan'),('type','previous_explanation'))
    if teaching:result['teaching_plan']=teaching
    prior=pick(context.get('learning_task'),('topic','last_substantive_query','last_user_question',
        'last_explanation','unresolved','understanding','position','current_position','references','explanation_role'))
    if prior:result['learning_task']=prior
    if context.get('question_plan'):
        qp=context['question_plan'];numbers={e.get('evidence_id'):i for i,e in enumerate(evidence,1)}
        if qp.get('quote_binding'):
            from .goal_evidence import generation_goals
            result['question_plan']={'goals':generation_goals(qp,evidence)}
            return result
        result['question_plan']={
            'learning_task':qp.get('learning_task'), 'answer_outline':qp.get('answer_outline',[]),
            'subquestions':[{'id':q['id'],'question':q['question'],**pick(q,('question_types',)),
                'source_numbers':[numbers[x] for x in q.get('selected_evidence_ids',[]) if x in numbers]}
                for q in qp.get('subquestions',[])],
            'coverage':[{**pick(c,('id','sufficient','missing_concepts')),
                'source_numbers':[numbers[x] for x in c.get('evidence_ids',[]) if x in numbers]}
                for c in qp.get('coverage',[])]}
    return result
