"""Check that each mark answers a demand in the question."""
import re

VERSION = 3
DEFINITION_RULE = ('定义题按资料所支持的独立必要要素拆点，例如对象、核心机制、必要条件或目标。'
                   '同一个定义可以有多个定义得分点，逐点计分；同义改写不重复给分。'
                   '资料支持多个必要要素却只给整句一个分，或把可选例子当定义要素，均须驳回。')
ROLES = '方法|原因|类型|种类|分类|组成|步骤|条件|来源|定义'
ROLE = {'种类': '类型', '分类': '类型'}
NUMBERS = dict(zip('一二两三四五六七八九十', (1,2,2,3,4,5,6,7,8,9,10)))
POINT_AUDIT = (
    '对每道主观题先拆分题干要求（如定义、方法、原因、类型、组成、步骤、条件、来源）。'
    + DEFINITION_RULE +
    '列举题的每一项须属于同一层级；定义和方法分别给分。实现步骤、前提、用途、影响、例子和某一方法的具体算法，'
    '只有题干另有要求时才单独计分。名称或准确同义词足以回答列举题，且不得漏掉题干规定的项数。'
    '输出 groups 对象，键为题目ID，值是按题干顺序列出的独立要求，每项形如 {"id":"1","label":"网络分析的定义","role":"定义"}。'
    '性质相同但对象不同的小问也要分别列组。定义内的多个要素属于同一个定义组。只有题干明确给出小问分值时才填写 points 字段。'
    '检查参考答案是否直接完成要求。输出 checks 对象，键为题目ID，值为按 scoring_points 顺序排列的数组。'
    '每项给出 {"index":1,"group_id":"1","role":"定义","required":true,"evidence_id":"原文证据ID"}；'
    'required 仅在该点直接回答题干且层级正确时为 true。role 用上述标准名，其余可填“其他”。'
)


def demand(prompt):
    """Recognize clear list requirements without guessing ambiguous wording."""
    text = re.sub(r'[。？！?！\s]+$', '', prompt)
    tail = re.search(rf'({ROLES})$', text)
    roles = {ROLE.get(tail[1], tail[1])} if tail else set()
    compound = re.search(rf'({ROLES}|概念)(?:和|及|与|、|以及)(?:其|常见|主要|基本|收集)*({ROLES})$', text)
    if compound:
        roles.add(ROLE.get(compound[1], '定义' if compound[1]=='概念' else compound[1]))
    counts = {}
    for count in re.finditer(
        rf'(?:列举|列出|写出|说出|举出|说明|介绍|简述|以及|和|与|及|、|哪|有)([1-9][0-9]*|[{"".join(NUMBERS)}])'
        rf'(?:种|类|项|个|条|点|步)[^，。；！？]{{0,16}}?({ROLES})(?=$|[，。；！？和与及、])', text,
    ):
        role = ROLE.get(count[2], count[2])
        roles.add(role)
        counts[role] = int(count[1]) if count[1].isascii() else NUMBERS[count[1]]
    return roles, counts


def audit_points(question, checks):
    points = question.get('scoring_points', [])
    if not points:
        return False
    roles, counts = demand(question['prompt'])
    if question.get('type') == 'definition':
        roles.add('定义')
    if not isinstance(checks, list) or len(checks) != len(points):
        return False
    checked_roles = []
    for index, item in enumerate(checks, 1):
        if (not isinstance(item, dict) or type(item.get('index')) is not int or item['index'] != index
                or item.get('required') is not True or not isinstance(item.get('role'), str)
                or item.get('evidence_id') not in question['evidence_ids']):
            return False
        checked_roles.append(ROLE.get(item['role'], item['role']))
    found = set(checked_roles)
    if roles and not roles <= found:
        return False
    # Shorthand single-deliverable headings and definition + list questions
    # must not acquire another independently scored deliverable.
    if roles and (len(roles) > 1 or re.search(rf'({ROLES})[。？?！!\s]*$', question['prompt'])) \
            and found - roles and not re.search(r'[，；。]|并|分别|比较|说明其|解释其', question['prompt'].strip('。？！')):
        return False
    return all(checked_roles.count(role) == number for role, number in counts.items())

def build_grouped_rubric(question, groups, checks):
    if not isinstance(groups, list) or not groups or not audit_points(question, checks):
        return None
    by_id = {}
    for group in groups:
        if (not isinstance(group, dict) or not isinstance(group.get('id'), str) or not group['id']
                or group['id'] in by_id or not isinstance(group.get('label'), str) or not group['label'].strip()
                or not isinstance(group.get('role'), str) or not group['role']):
            return None
        by_id[group['id']] = group
    if len({group['label'].strip() for group in groups}) != len(groups):
        return None
    slots = {gid: [] for gid in by_id}
    for check in checks:
        gid = check.get('group_id')
        if not isinstance(gid, str) or gid not in by_id or check['role'] != by_id[gid]['role']:
            return None
        slots[gid].append(check['index'])
    if not all(slots.values()):
        return None
    total = round(question['points'] * 10)
    declared = {}
    for gid, group in by_id.items():
        value = group.get('points')
        if value is None:
            continue
        if type(value) not in (int, float) or not 0 < value <= question['points']:
            return None
        declared[gid] = round(value * 10)
    remaining = total - sum(declared.values())
    implicit = [gid for gid in by_id if gid not in declared]
    if remaining < 0 or (not implicit and remaining):
        return None
    for index, gid in enumerate(implicit):
        declared[gid] = (index+1)*remaining//len(implicit) - index*remaining//len(implicit)
    rubric = []
    for gid, group in by_id.items():
        indices = slots[gid]
        if declared[gid] < len(indices):
            return None
        for offset, index in enumerate(indices):
            units = (offset+1)*declared[gid]//len(indices) - offset*declared[gid]//len(indices)
            rubric.append({'id': str(index), 'point': question['scoring_points'][index-1], 'weight': units/10,
                           'group_id':gid, 'requirement':group['label'].strip(),
                           'evidence_id':checks[index-1]['evidence_id']})
    return sorted(rubric, key=lambda item: int(item['id']))


def audit_diagnostics(question, groups, checks):
    """Actionable audit feedback for retries and admin traces, without relaxing checks."""
    prefix='题目'+str(question['id'])+'：'
    if not isinstance(groups,list) or not groups:
        return [prefix+'审题输出缺少groups小问分组；定义题须包含role为定义的分组。']
    if not isinstance(checks,list) or len(checks)!=len(question.get('scoring_points',[])):
        return [prefix+'checks必须与scoring_points一一对应，不能漏项或多项。']
    for index,item in enumerate(checks,1):
        if not isinstance(item,dict):return [prefix+'第'+str(index)+'项checks不是对象。']
        if type(item.get('index')) is not int or item['index']!=index:
            return [prefix+'checks.index须为从1开始的连续整数。']
        if item.get('required') is not True:return [prefix+'第'+str(index)+'得分点不是题干直接要求的必要内容，应修改出题而非放宽审查。']
        if item.get('evidence_id') not in question['evidence_ids']:
            return [prefix+'第'+str(index)+'得分点引用了不在本题evidence_ids中的依据。']
    roles,counts=demand(question['prompt'])
    return [prefix+'小问分组与得分点未通过校验；请核对group_id、role一致性、独立小问和分值。'
            +'题干要求角色='+','.join(sorted(roles))+'；规定项数='+str(counts)+'。定义的多个必要要素应归同一个定义组，不得另加应用或例子。']
