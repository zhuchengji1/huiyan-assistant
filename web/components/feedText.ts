export function formatFeedSummary(text: string): string {
  return text
    .replace(/(^|[。！？；;，,\n])\s*(?:作者观点|作者认为|博主观点|视频观点)\s*[：:]\s*/g, '$1')
    .replace(/（作者观点）|\(作者观点\)/g, '')
    .replace(/((?:差额比|比例|比率|配比)(?:为|约为)?\s*\d+(?:\.\d+)?)\s*[:：]\s*(?=\d)/g, '$1比')
    .replace(/(?<!\d)([01]?\d|2[0-3])[:：]([0-5]\d)(?:[:：]([0-5]\d))?(?!\d)/g,
      (_, hour, minute, second) => `${Number(hour)}时${minute}分${second ? `${second}秒` : ''}`)
    .replace(/(\d)\s*[:：]\s*(?=\d)/g, '$1比')
    .replace(/[：:](?!\/\/)/g, '，')
    .replace(/[；;]/g, '。')
    .replace(/([。！？!?])(?:\s*[。！？!?，,、])+/g, '$1')
    .replace(/[，,、]+(?=[。！？!?])/g, '')
    .replace(/[，,、]{2,}/g, '，')
    .replace(/^[\s，,、]+|[\s，,、]+$/g, '');
}

const mathTopic = /极限|无穷小|中值定理|积分|绝对值|导数|微分|级数|矩阵|行列式|特征值|概率|随机变量/;
const overview = /方法对比|对比讲解|方法比较|方法辨析|方法总结|总结.{0,18}方法|知识补充|高频考点|大复盘|专题复盘/;
const workedProblem = /[-－—]\s*\d+\s*题|第\s*\d+\s*题|[【〔]例题[】〕]|一道题|这(?:道)?题|本题|单题精讲|例题讲解/;

export function mathProblemContext(title: string, summary: string): string | null {
  if (overview.test(title) || !workedProblem.test(title)) return null;
  const topic = title.match(mathTopic)?.[0] ?? summary.match(mathTopic)?.[0];
  if (/考研阅读|英[一二]|英语|政治|作文/.test(title)) return null;
  if (!topic && !/考研数学|高数|高等数学|线性代数|可爱因子/.test(title)) return null;

  if (title.includes('可爱因子') && /定积分定义/.test(summary)) {
    return '这道题求 n 项和的极限。看如何识别与主体同量级的因子，并把求和写成定积分。';
  }
  if (title.includes('等价无穷小')) {
    return '这道题考查等价无穷小。看原式怎样改写，以及改写后在哪一步可以做等价替换。';
  }
  if (title.includes('积分中值定理')) {
    return '这道题用积分中值定理处理极限。跟着板书看定理的适用条件，以及积分式如何改写。';
  }
  if (title.includes('绝对值') && /对称区间/.test(summary)) {
    return '这道题求含绝对值的积分极限。看怎样拆分绝对值，再用对称区间和奇偶性化简。';
  }
  return topic
    ? `这道题围绕${topic}展开。可结合题设和板书看关键变形。`
    : '看视频中的题干和板书，重点留意从题设到第一步推导的转换。';
}
