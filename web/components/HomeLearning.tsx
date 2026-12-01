'use client';
import {useEffect,useState} from 'react';
import Link from 'next/link';
import {api,post,useHub,Modal,ProfileDialog} from './Hub';
import {publicPath} from './paths';
import StudyPhotos from './StudyPhotos';
import {LoadingRing} from './LoadingProgress';

const pageLabel=(name?:string)=>/\.pptx?$/i.test(name||'')?'幻灯片':/\.docx?$/i.test(name||'')?'预览页':'页码';

export default function HomeLearning(){
 const h=useHub();const [data,setData]=useState<any>(null),[today,setToday]=useState<any>(null),[editing,setEditing]=useState(false),[profile,setProfile]=useState(false),[error,setError]=useState('');
 const [scheduleOpen,setScheduleOpen]=useState(false),[fullPlan,setFullPlan]=useState<any>(null),[planError,setPlanError]=useState('');
 const openPlan=async(mode:'schedule'|'edit')=>{
  setFullPlan(null);setPlanError('');
  if(mode==='schedule')setScheduleOpen(true);else setEditing(true);
  try{setFullPlan((await api('/home')).plan);}
  catch(err:any){setPlanError(err.message);}
 };
 const load=async()=>{try{const overview=await api('/home/overview');setData(overview);setToday(overview.today);setError('');}catch(e:any){setError(e.message);}};
 useEffect(()=>{if(!h.ready)return;load();const timer=setInterval(()=>{if(!document.hidden)void load();},15000);return()=>clearInterval(timer);},[h.ready,h.profile?.daily_minutes]);
 const plan=data?.plan,target=data?.target;const remaining=h.profile?.exam_date?Math.max(0,Math.ceil((new Date(h.profile.exam_date+'T00:00:00+08:00').getTime()-Date.now())/86400000)):null;
 const seconds=today?.seconds||0;
 const learning=(plan?.today||[]).filter((unit:any)=>unit.kind!=='practice');
 const practice=(plan?.today||[]).filter((unit:any)=>unit.kind==='practice');
 const documentPage=(id:string)=>{const doc=h.documents.find(item=>item.id===id);return doc?.processing.course_role==='lecture'?'幻灯片':pageLabel(doc?.original_name);};
 const renderUnit=(u:any)=>{
  const isReading=u.kind!=='practice';
  const round=u.round===1?'一轮基础':'二轮复习';
  const range=`${u.start_page}${u.end_page>u.start_page?`–${u.end_page}`:''}`;
  const pageRange=u.document_id?`${documentPage(u.document_id)} ${range}`:'';
  const pendingPages=isReading?Array.from({length:u.end_page-u.start_page+1},(_,i)=>i+u.start_page)
   .filter(page=>!u.observed_pages.includes(page)):[];
  const readingHref=u.document_id?`/reading?document=${u.document_id}&page=${pendingPages[0]||u.start_page}`:undefined;
  const references=!!u.references?.length&&<details><summary>教材参考（按需阅读）</summary>{u.references.map((r:any)=><p key={r.document_id+r.start_page}><Link href={`/reading?document=${r.document_id}&page=${r.start_page}`}>{r.title} · {documentPage(r.document_id)} {r.start_page}{r.end_page>r.start_page?`–${r.end_page}`:''} →</Link><small>{r.note}</small></p>)}</details>;
  const unlinked=<p className="notice">未关联教材；这是主题安排，暂不能从阅读或练习自动推进。可在计划中关联专业课资料。</p>;
  if(isReading)return <div className="study-material-card" key={u.round+u.id}>
   <StudyMaterialRow round={round} title={u.title} href={readingHref} pages={pageRange} status={`阅读 · 约${u.allocated_minutes}分钟 · ${u.status}`}/>
   {!readingHref&&unlinked}{references}
  </div>;
  return <div className="today-plan" key={u.round+u.id}>
   <span className="badge">{round}</span><strong>{u.title}</strong>
   <small>练习 · 约{u.allocated_minutes}分钟 · {u.status}</small>
   {u.document_id?<Link className="text-link" href={`/practice?document=${u.document_id}&start=${u.start_page}&end=${u.end_page}`}>打开对应练习范围 · {pageRange} →</Link>:unlinked}
   {references}
  </div>;
 };
 return <div className="home-learning">
 {error&&<p className="error" role="alert">{error}</p>}
 <section className="dashboard-card target-card">
  <header className="home-card-heading">
   <h2>你的目标</h2>
   <button className="home-action" onClick={()=>setProfile(true)}>编辑档案</button>
  </header>
  <div className="target-school">
   {h.profile?.target_school==='深圳大学'&&<span className="szu-emblem" role="img" aria-label="深圳大学校徽" style={{backgroundImage:`url(${publicPath('/favicon.svg')})`}}/>}
   <strong>{h.profile?.target_school||'先设置你的目标院校'}</strong>
  </div>
  <p className="target-major">{h.profile?.major||'专业待完善'}</p>
  {target&&<p className="muted">{target.college} · {target.course}</p>}
  <div className="progress-stats">
   <div><span>今日有效学习</span><strong>{Math.floor(seconds/3600)}<small>小时</small>{Math.floor(seconds%3600/60)}<small>分钟</small></strong></div>
   <div>
    <span>距离确认考试日</span>
    <strong>{remaining??'—'}<small>{remaining===null?'日期待确认':'天'}</small></strong>
    <time>{new Date().toLocaleDateString('zh-CN',{timeZone:'Asia/Shanghai',month:'long',day:'numeric',weekday:'long'})}</time>
   </div>
  </div>
  {target&&<details className="target-exam">
   <summary className="home-action">专业课题型与考查方向</summary>
   <p>{target.formats}</p>
   <div className="exam-modules">{target.modules.map((m:any)=><div key={m.title}>
    <strong>{m.title} · 约{m.weight}%</strong>
    <small>{m.book}</small>
   </div>)}</div>
   <div className="source-links">{target.sources.filter((s:any)=>s.title==='803考试大纲').map((s:any)=><a key={s.url} href={s.url} target="_blank" rel="noreferrer">{s.title} ↗</a>)}</div>
  </details>}
 </section>
 <section className="dashboard-card round-plan">
  <header className="home-card-heading">
   <h2>学习进度</h2>
   <DailyStudyProgress targetMinutes={h.profile?.daily_minutes??plan?.daily_minutes} studiedSeconds={today?.course_seconds??0}/>
   <button className="home-action" onClick={()=>void openPlan('edit')}>{plan?.configured?'编辑轮次计划':'设置轮次计划'}</button>
  </header>
  {plan?.configured?<div className="round-overview">{plan.rounds.map((round:any)=><div key={round.number}>
   <strong>{round.name}</strong>
   <small>{round.start||'起止日期未记录'}{round.end?' — '+round.end:''}</small>
   {round.reported_complete?<p>一轮已结束</p>:<>
    <p>记录覆盖 {round.covered_units} / {round.unit_count} 单元</p>
    <p>{plan.scope_pending?'学习范围待补充':'尚需约 '+round.remaining_minutes+' 分钟'}{round.expired?' · 本轮已到期':''}</p>
   </>}
   {round.unscheduled_minutes>0&&<p className="error">容量缺口 {round.unscheduled_minutes} 分钟</p>}
  </div>)}</div>:<div className="empty-state short">
   <strong>还没有复习轮次</strong><p>设置两轮日期、每日专业课时间和学习范围后生成安排。</p>
  </div>}
  <section className="home-study-section today-learning" aria-labelledby="today-learning">
  <header className="home-subheading">
   <h3 id="today-learning">今日学习</h3>
   {plan?.configured&&<button type="button" className="home-action" aria-haspopup="dialog" onClick={()=>void openPlan('schedule')}>自动调整与全部安排</button>}
  </header>
  {scheduleOpen&&plan?.configured&&<Modal title="自动调整与全部安排" close={()=>setScheduleOpen(false)}>
  {fullPlan?<><dl className="plan-rules">
   <div><dt>重新排期</dt><dd>未覆盖的工作量按单元顺序排进剩余日期，按档案中的每日目标分配。</dd></div>
   <div><dt>容量不足</dt><dd>超出容量的分钟数列为缺口，历史记录和轮次截止日保留。</dd></div>
   <div><dt>进度统计</dt><dd>每轮单独统计阅读和练习记录。照片可作学习记录，掌握程度另行评估。</dd></div>
  </dl>{fullPlan.rounds.map((r:any)=><div key={r.number}><h3>{r.name} · {r.moved_units} 个单元推后</h3>{r.items.map((u:any)=><div className="plan-audit" key={u.id}><strong>{u.title} · {u.kind==='practice'?'练习':'阅读'}</strong><small>原安排 {u.original_date} → {u.allocations[0]?.date||'本轮无剩余容量'} · {u.status}（{u.coverage}%）</small>{u.allocations.map((a:any)=><span className="badge" key={a.date}>{a.date} · {a.minutes}分</span>)}{!!u.unscheduled_minutes&&<p className="error">未排入 {u.unscheduled_minutes} 分钟</p>}<small>已记录{documentPage(u.document_id)}：{u.observed_pages.join('、')||'无'}；关联练习提交：{u.submission_ids.length}次</small></div>)}</div>)}</>:<p role={planError?'alert':'status'}>{planError||'正在读取安排…'}</p>}
  </Modal>}
  <section className="home-study-group" aria-labelledby="pending-learning">
   <h4 id="pending-learning">待学习</h4>
   {learning.length?learning.map(renderUnit):<p className="muted home-study-empty">{plan?.configured?'今天没有待学安排。':'设置轮次计划后查看当天安排。'}</p>}
  </section>
  <section className="home-study-group learning-journal" aria-labelledby="recorded-learning">
   <h4 id="recorded-learning">已学习</h4>
   {today?.reading?.length?today.reading.map((record:any)=><div className="study-material-card" key={record.document_id}>
    <StudyMaterialRow title={record.title} href={`/reading?document=${record.document_id}&page=${record.pages.at(-1)}`}
     pages={`${documentPage(record.document_id)} ${record.pages.join('、')}`} status="今日已读"/>
   </div>):<p className="muted home-study-empty">今天暂无阅读记录。</p>}
   <StudyPhotos records={data?.offline||[]} today={today?.date} reload={load}/>
  </section>
  </section>
  <section className="home-study-section" aria-labelledby="today-practice">
   <header className="home-subheading">
    <h3 id="today-practice">今日练习</h3>
    <span className="home-study-count">已提交 {today?.practice_count||0} 次</span>
   </header>
   {practice.length?practice.map(renderUnit):<p className="muted home-study-empty">今天暂无计划练习。</p>}
  </section>
 </section>
 {editing&&(fullPlan?<PlanEditor value={fullPlan.config} target={target} close={()=>setEditing(false)} saved={load}/>:<Modal title="专业课轮次计划" close={()=>setEditing(false)}><p role={planError?'alert':'status'}>{planError||'正在读取计划…'}</p></Modal>)}{profile&&<ProfileDialog close={()=>setProfile(false)}/>}
 </div>;
}

function StudyMaterialRow({round,title,href,pages,status}:{round?:string;title:string;href?:string;pages:string;status:string}){
 return <div className="study-material-row">
  {round&&<span className="badge">{round}</span>}
  <div className="study-material-heading">
   {href?<Link className="study-material-title" href={href}>{title}</Link>:<strong className="study-material-title">{title}</strong>}
   {pages&&<span className="study-material-meta">{pages}</span>}
   <div className="study-material-meta study-material-status">{status}</div>
  </div>
 </div>;
}

function DailyStudyProgress({targetMinutes,studiedSeconds}:{targetMinutes?:number;studiedSeconds:number}){
 if(!targetMinutes)return null;
 const targetSeconds=targetMinutes*60;
 const studiedMinutes=Math.floor(studiedSeconds/60);
 const minutesLeft=Math.ceil(Math.max(0,targetSeconds-studiedSeconds)/60);
 const description=`已学 ${studiedMinutes} 分钟，剩余 ${minutesLeft} 分钟，每日目标 ${targetMinutes} 分钟`;
 return <div className="daily-study-progress" title="统计轮次资料及参考资料的有效阅读和练习时间">
  <div className="study-progress-caption"><span>已学 <strong>{studiedMinutes}</strong> 分钟</span><span>剩余 {minutesLeft} 分钟</span></div>
  <LoadingRing max={targetSeconds} value={Math.min(studiedSeconds,targetSeconds)} label={description}/>
 </div>;
}

function PlanEditor({value,target,close,saved}:{value:any;target:any;close:()=>void;saved:()=>Promise<void>}){
 const h=useHub();const [v,setV]=useState<any>(value||{rounds:[{start:'',end:''},{start:'',end:''}],daily_minutes:h.profile?.daily_minutes||120,units:[]}),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 const unit=(i:number,k:string,val:any)=>setV((old:any)=>({...old,units:old.units.map((u:any,n:number)=>n===i?{...u,[k]:val}:u)}));
 return <Modal title="专业课轮次计划" close={close}><form className="form-stack plan-editor" onSubmit={async e=>{e.preventDefault();setBusy(true);try{await post('/home/plan',v,'PUT');await saved();close();}catch(e:any){setError(e.message);}finally{setBusy(false);}}}><p className="muted">未结束的轮次使用同一单元清单，分别记录进度；已结束的一轮保留你的确认，不补造历史记录。单元按列表顺序安排，先修内容请放在前面。预计分钟数为每轮工作量估计，可随学习情况调整。草稿默认60分钟只是可编辑占位，请按真实范围修改，不代表系统已评估教材工作量。</p>{v.rounds.map((r:any,i:number)=><fieldset key={i}><legend>{i===0?'一轮基础':'二轮复习'}</legend>{i===0&&<label className="check-line"><input type="checkbox" checked={!!r.reported_complete} onChange={e=>setV({...v,rounds:v.rounds.map((x:any,n:number)=>n===0?{...x,reported_complete:e.target.checked}:x)})}/>一轮已结束（历史起止日期可留空）</label>}{['start','end'].map(k=><label key={k}>{k==='start'?'开始日期':'结束日期'}<input required={!r.reported_complete} type="date" value={r[k]||''} onChange={e=>setV({...v,rounds:v.rounds.map((x:any,n:number)=>n===i?{...x,[k]:e.target.value}:x)})}/></label>)}</fieldset>)}{h.profile?<p className="muted">每日目标 {h.profile.daily_minutes} 分钟，在学习档案中调整。</p>:<label>每日专业课可用分钟<input required type="number" min={15} max={1440} value={v.daily_minutes} onChange={e=>setV({...v,daily_minutes:Number(e.target.value)})}/></label>}<h3>学习单元</h3>{!v.units.length&&target&&<button type="button" className="secondary" onClick={()=>setV({...v,units:target.modules.map((m:any)=>({id:crypto.randomUUID(),title:m.title,document_id:'',kind:'reading',start_page:1,end_page:1,minutes:60}))})}>按803考纲预填四个模块草稿</button>}{v.units.map((u:any,i:number)=><fieldset key={u.id}><legend>单元{i+1}</legend><label>主题或章节<input required value={u.title} onChange={e=>unit(i,'title',e.target.value)}/></label><label>学习形式<select value={u.kind} onChange={e=>unit(i,'kind',e.target.value)}><option value="reading">阅读／复习</option><option value="practice">练习</option></select></label><label>关联专业课资料<select value={u.document_id||''} onChange={e=>unit(i,'document_id',e.target.value)}><option value="">暂不关联（不能自动推进）</option>{h.documents.map(d=><option value={d.id} key={d.id}>{d.title}</option>)}</select></label><div className="plan-input-row">{[['start_page','起始位置'],['end_page','结束位置'],['minutes','每轮预计分钟']].map(([k,t])=><label key={k}>{t}<input required type="number" min={k==='minutes'?5:1} value={u[k]} onChange={e=>unit(i,k,Number(e.target.value))}/></label>)}</div><button type="button" className="quiet" disabled={i===0} onClick={()=>setV({...v,units:v.units.map((x:any,n:number)=>n===i-1?v.units[i]:n===i?v.units[i-1]:x)})}>上移</button><button type="button" className="quiet" onClick={()=>setV({...v,units:v.units.filter((_:any,n:number)=>n!==i)})}>移除此单元</button></fieldset>)}<button type="button" className="secondary" onClick={()=>setV({...v,units:[...v.units,{id:crypto.randomUUID(),title:'',document_id:'',kind:'reading',start_page:1,end_page:1,minutes:60}]})}>＋ 添加学习单元</button><p className="footnote">缺少教材时可先安排主题，但不会伪造页码或章节覆盖记录。照片记录单独保存。</p>{error&&<p className="error" role="alert">{error}</p>}<button className="primary" disabled={busy}>{busy?'保存中…':'保存并重新安排'}</button></form></Modal>;
}

