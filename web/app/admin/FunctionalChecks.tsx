const modules:Record<string,string>={test_workbench:'登录、资料与练习流程',test_ai_contracts:'AI调用与引用约束',test_assessment:'出题与评分',test_course803:'专业课资料与练习',test_assistant_hub:'跨页面对话',test_assistant_subjects:'科目分类',test_learning_upgrade:'学习任务与追问',test_home:'首页与学习安排',test_evaluation:'评测运行与指标',test_flow_diagnostics:'流程诊断',test_hindsight_projection:'长期记忆',test_reading:'资料阅读',test_reader_annotations:'阅读批注',test_articles:'公众号内容处理',test_videos:'视频内容处理'};

export default function FunctionalChecks({results}:{results:any[]}){
 const records=results.filter(r=>r.feature==='functional');
 if(!records.length)return <p className="eval-footnote">本批次未运行平台功能契约检查；不能把AI任务通过率当成功能测试通过率。</p>;
 return <div className="functional-checks">{records.map(r=>{
  const checks:any[]=r.detail?.cases||[],hasChecks=Array.isArray(r.detail?.cases),groups=new Map<string,any[]>();
  checks.forEach(c=>{const name=c.class||'未记录模块';groups.set(name,[...(groups.get(name)||[]),c])});
  return <div key={r.case_id}>
   <div className="functional-counts"><span>实际检查项 <strong>{r.detail?.tests??'—'}</strong></span><span>通过 <strong>{hasChecks?checks.filter(c=>c.status==='passed').length:'—'}</strong></span><span>失败 / 错误 <strong>{r.detail?.failed??'—'}</strong></span><span>跳过 <strong>{hasChecks?checks.filter(c=>c.status==='skipped').length:'—'}</strong></span></div>
   <p className="eval-footnote">这些是代码级功能契约检查。浏览器交互、实时抓取和音频识别需另外实测，不能由此推断全部通过。</p>
   <details><summary>查看各功能模块的检查项</summary>{[...groups].map(([name,items])=><details className="functional-module" key={name}><summary>{modules[name.split('.').at(-1)||'']||name.split('.').at(-1)?.replace(/^test_/,'')}<span>{items.filter(c=>c.status==='passed').length}/{items.length} 通过</span></summary><ul>{items.map((c,i)=><li key={i}><code>{c.name}</code><span>{({passed:'通过',skipped:'跳过',failed:'失败',error:'错误'} as Record<string,string>)[c.status]||c.status}</span></li>)}</ul></details>)}</details>
  </div>;
 })}</div>;
}
