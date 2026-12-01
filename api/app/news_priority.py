"""Explainable importance for the target exam, never inferred from creator hype."""
import re


def importance(title, official, year=2027):
    if not official:return 0,''
    years=re.findall(r'20\d{2}',title)
    if years and str(year) not in years:return 0,''
    if re.search(r'调整|变更|更正',title) and re.search(r'考试|科目|专业|大纲|报名',title):
        return 100,'考试或报考要求变更'
    if re.search(r'考试大纲|初试科目|专业目录|参考书目',title):
        return 95,'目标专业考试依据'
    if re.search(r'报名不符合|报考资格|材料审核|资格审核|补交材料',title):
        return 90,'报考资格与材料要求'
    if re.search(r'招生章程|报名须知|报考须知',title):
        return 70,'本年度报考规则'
    if re.search(r'硕士.*招生.*管理规定',title):
        return 60,'全国研招规定'
    return 0,''
