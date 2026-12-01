"""What each question asks for and how to explain that part of the answer."""
import re


GUIDANCE = {
    'definition': '先说清含义及定义条件',
    'principle': '解释为什么成立，交代因果或推导条件',
    'comparison': '沿同一维度对照各对象，说明边界',
    'classification': '说明分类依据和各类别的归属',
    'procedure': '按实际步骤及先后关系解释',
    'applicability': '明确什么时候能用、何时失效及缺失条件',
    'calculation': '交代变量、单位、条件和公式，按已知量代入',
    'error_analysis': '定位错误原句，依据原文解释并给出正确说法',
}


def infer(text):
    rules = {
        'applicability': r'能否|是否可以|能不能|适用|前提|条件|限制|什么时候|能直接',
        'calculation': r'计算|算出|求值|公式|代入|数值',
        'comparison': r'区别|差异|对比|比较|分别|异同',
        'classification': r'分类|归类|哪一类|类型有哪些',
        'procedure': r'步骤|流程|先后|如何操作|怎么处理',
        'principle': r'为什么|原理|原因|机制|关系|影响|反映|推导',
        'definition': r'定义|是什么|含义|概念|是什么东西',
        'error_analysis': r'怎么错|错因|哪里错|扣分|错误原因',
    }
    return [key for key, pattern in rules.items() if re.search(pattern, text)][:2] or ['principle']
