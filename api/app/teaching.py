"""Small teaching plans, separate from task/subject classification."""
import re

RULES={
 'classification':'先说明分类轴和资料范围，再给具体归属。相同方法可按数据模型、维度、用途等分在不同类别；结合课件体例回答并说明教材其他分类，不用宽泛上位词代替题目要的类别。标题与目录的父子层级也能提供分类关系，不能仅因是目录便丢弃。没有对应分类依据时明确缺项。',
 'memorization':'用户要压缩记忆。概念记忆先给定义核心，再按要求列点；明确只问特征、步骤、方法时保留该范围。不能用实现细节、编辑错误、特征列表或额外应用替代基本定义。找不到定义依据时明确说明，不能把相关特征称作定义。口诀只是辅助，不另添必答内容。',
 'reexplain':'先定位学生卡点；用与上次不同的表示方式讲解。必要时只问一个关键问题，不重复扩写原回答。结尾可给一项短自检，不擅自认定学生已懂。',
 'error_analysis':'先引学生原答中实际存在的错误句，再解释与资料冲突的关系，给出改写；只使用已保存的评分点和分数，不另加必答项或改成绩。',
 'calculation':'先核对所需条件、单位和数据；缺关键数据先具体询问。展示公式、代入、结果与含义；没有实际工具调用时明确是公式推算，不能声称工具返回。',
 'comparison':'先交代比较维度；按每个维度对照双方，分别核对依据。不要先各讲一遍再重复比较；资料只支持一方时明确另一方缺依据。',
 'definition':'先用一句话直观解释，再对齐原文必要定义条件；例子是辅助理解，不自动成为必答得分点。',
 'application':'先辨明适用条件，再解释选择方法的理由和步骤；将教材事实、推导、教学假设分开。',
 'learning_review':'只依据实际学习事件归纳，不把一次提问等同薄弱或一次答对等同掌握；区分用户自述、练习结果和你的建议，给出可回看的事件依据。',
 'explanation':'围绕当前疑问给结论和必要依据，保留适用条件，不堆砌无关扩展。'}

def plan(question,context):
    tasks=context.get('task_plan',{}).get('tasks',[])
    if 'learning_review' in tasks:kind='learning_review'
    elif re.search(r'还是.{0,4}(不懂|没懂|不明白)|没听懂|换个.{0,5}(例子|说法)|再.{0,4}(解释一下|讲一遍)|举个例子',question):kind='reexplain'
    elif re.search(r'不太好记|不好记|记不住|列成.{1,4}条|口诀',question):kind='memorization'
    elif re.search(r'错在哪|哪里错|为什么.{0,5}(错|扣分)|错因|我的.{0,4}答案',question):kind='error_analysis'
    elif re.search(r'计算|怎么算|求.{0,8}(值|结果)|代入|算一下',question):kind='calculation'
    elif re.search(r'区别|区分(?!析)|分不清|比较(?!好|难|快|慢|清楚|合适|容易|方便)|对比|异同|有何不同|有什么不同',question):kind='comparison'
    elif re.search(r'属于|归类|归属|(?:哪|什么).{0,3}类|分类体系|分类依据|(?:怎么|如何)分类',question):kind='classification'
    elif re.search(r'怎么.{0,3}(连起来|串起来|联系)|如何.{0,3}(连起来|串起来|衔接)|怎样连成',question):kind='explanation'
    elif re.search(r'是什么|定义|含义|叫什么|哪种.*方式',question):kind='definition'
    elif re.search(r'如何|怎么|适用|什么时候用',question):kind='application'
    else:kind='explanation'
    prior=context.get('learning_task',{})
    focus=re.match(r'^([^。？！\n，,]{2,32}?)(?:不太好记|不好记|记不住)',question) if kind=='memorization' else None
    entity=focus[1].strip() if focus else ''
    is_definition=entity and not re.search(r'特征|特点|步骤|流程|方法|类型|优缺点|应用|用途|公式|证明|性质|定理|条件',entity)
    classification_focus=(context.get('task_plan',{}).get('retrieval_query') or question)+' 分类体系 类型归属' if kind=='classification' else ''
    return {'version':2,'type':kind,'instruction':RULES[kind],
            'retrieval_focus':classification_focus or (entity+'是什么？定义' if is_definition else entity+' 的要点' if entity else ''),
            'previous_explanation':prior.get('last_explanation','')[:800] if kind=='reexplain' else '',
            'must_not_infer_mastery':True}
