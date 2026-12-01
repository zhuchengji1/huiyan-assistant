'use client';
import {useEffect,useRef,useState} from 'react';
import {api,post,useHub,Modal} from './Hub';
import type {HomeNews} from './HomeAssistant';
import PinStar from './PinStar';
import ReaderIcon from './ReaderIcons';
import {matchesReadingSearch} from './readerTypes';
import {formatFeedSummary,mathProblemContext} from './feedText';
const categories = [['all','筛选科目'],['math','数学'],['english','英语'],['politics','政治'],['major','专业课'],['official','官方'],['other','其他']];
const categoryLabels = Object.fromEntries(categories);
const date=(n:number)=>n?new Date(n*1000).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'}):'尚未检查';
export default function VideoFeed({onExplain,onNewsChange}:{onExplain?:(item:HomeNews)=>void;onNewsChange?:(items:HomeNews[])=>void}){
 const h=useHub();const [feed,setFeed]=useState<any>(null),[articles,setArticles]=useState<any>(null),[error,setError]=useState(''),[sending,setSending]=useState(false),[mid,setMid]=useState(''),[name,setName]=useState(''),[year,setYear]=useState('2027'),[wxUrl,setWxUrl]=useState(''),[filter,setFilter]=useState('all'),[page,setPage]=useState(1);
 const [category,setCategory]=useState('all'),[query,setQuery]=useState('');
 const [subjectOpen,setSubjectOpen]=useState(false);
 const subjectMenu=useRef<HTMLDivElement>(null);
 const subjectTrigger=useRef<HTMLButtonElement>(null);
 useEffect(()=>{
  if(!subjectOpen)return;
  const closeOutside=(event:PointerEvent)=>{if(!subjectMenu.current?.contains(event.target as Node))setSubjectOpen(false);};
  const closeOnEscape=(event:KeyboardEvent)=>{
   if(event.key==='Escape'){setSubjectOpen(false);subjectTrigger.current?.focus();}
  };
  document.addEventListener('pointerdown',closeOutside);
  document.addEventListener('keydown',closeOnEscape);
  return()=>{
   document.removeEventListener('pointerdown',closeOutside);
   document.removeEventListener('keydown',closeOnEscape);
  };
 },[subjectOpen]);
 const [sourcesOpen,setSourcesOpen]=useState(false);
 const [prefs,setPrefs]=useState<any>({});
 const fastUntil=useRef(0);
 const load=async()=>{try{const [v,a,home]=await Promise.all([api('/videos?compact=true'),api('/articles?compact=true'),api('/home/preferences')]);setFeed(v);setArticles(a);setPrefs(home||{});setError('');}catch(e:any){setError(e.message);}};
 useEffect(()=>{if(h.ready)void load();},[h.ready]);
 const checking=Boolean(feed?.checking||articles?.checking);
 useEffect(()=>{
  if(!h.ready)return;
  let last=Date.now();
  const refresh=()=>{if(!document.hidden){last=Date.now();void load();}};
  const timer=setInterval(()=>{if(Date.now()-last>=(checking||Date.now()<fastUntil.current?15000:60000))refresh();},5000);
  document.addEventListener('visibilitychange',refresh);
  return()=>{clearInterval(timer);document.removeEventListener('visibilitychange',refresh);};
 },[h.ready,checking]);
 const check=async()=>{fastUntil.current=Date.now()+90000;setSending(true);try{await Promise.all([post('/videos/check',{}),post('/articles/check',{})]);h.notify('已请求检查，新增内容会在处理后显示。');await load();}catch(e:any){setError(e.message);}finally{setSending(false);}};
 const vs=feed?.sources||[],as=articles?.sources||[];
 const videos=(feed?.entries||[]).map((e:any)=>({...e,kind:'video',url:`https://www.bilibili.com/video/${e.bvid}?p=1`}));
 const isPublished=(e:any)=>e.status==='title_only'||Boolean(e.result?.has_points);
 const entries=[...videos.filter(isPublished),...(articles?.entries||[])].sort((a:any,b:any)=>b.published-a.published);
 const pref=(e:any)=>prefs[(e.kind==='video'?'video':'article')+':'+e.id]||{};
 const isHidden=(e:any)=>!e.official&&(pref(e).hidden||(prefs._reduced_sources||[]).includes(e.source_id));
 const action=async(e:any,a:string)=>{try{setPrefs(await post('/home/news',{kind:e.kind,id:e.id,action:a}));}catch(err:any){h.notify(err.message);}};
 const hidden=entries.filter(isHidden);
 const newsOptions=JSON.stringify(entries.filter((e:any)=>!isHidden(e)).map((e:any)=>({id:e.id,title:e.title,kind:e.kind==='video'?'video':'article'})));
 useEffect(()=>{onNewsChange?.(JSON.parse(newsOptions));},[newsOptions,onNewsChange]);
 const interests=Object.entries(entries.reduce((o:any,e:any)=>{o[e.source]=(o[e.source]||0)+(pref(e).clicks||0);return o;},{})).filter(([,n]:any)=>n>0).sort((a:any,b:any)=>b[1]-a[1]).slice(0,3);
 const sourceClicks=entries.reduce((o:any,e:any)=>{o[e.source_id]=(o[e.source_id]||0)+(pref(e).clicks||0);return o;},{});
 const filtered=entries.filter((e:any)=>!isHidden(e)).filter((e:any)=>filter==='all'||e.kind===filter||filter==='interest'&&(e.official||sourceClicks[e.source_id]>0))
  .filter((e:any)=>category==='all'||(e.categories||['other']).includes(category))
  .filter((e:any)=>matchesReadingSearch(query,e.title,e.source,e.result?.summary,e.result?.transcript_summary));
 const defaultPins=filtered.filter((e:any)=>e.official&&e.priority>0)
  .sort((a:any,b:any)=>b.priority-a.priority||b.published-a.published||a.id.localeCompare(b.id)).slice(0,3);
 const manualPins=filtered.filter((e:any)=>pref(e).pinned===true)
  .sort((a:any,b:any)=>pref(b).pinned_at-pref(a).pinned_at||b.published-a.published);
 const pinned=[...manualPins,...defaultPins.filter((e:any)=>pref(e).pinned===undefined)];
 const pinnedIds=new Set(pinned.map((e:any)=>e.kind+e.id));
 const ordered=[...pinned,...filtered.filter((e:any)=>!pinnedIds.has(e.kind+e.id))];
 const totalPages=Math.max(1,Math.ceil(ordered.length/7)),currentPage=Math.min(page,totalPages);
 const visible=ordered.slice((currentPage-1)*7,currentPage*7);
 const changePage=(n:number)=>{setPage(n);document.querySelector('.daily-feed')?.scrollIntoView({block:'start',behavior:window.matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});};
 const offSubject=[
  ...(feed?.off_subject||[]).map((entry:any)=>({...entry,kind:'video',url:'https://www.bilibili.com/video/'+entry.bvid+'?p=1'})),
  ...(articles?.off_subject||[]).map((entry:any)=>({...entry,kind:'article'}))
 ].sort((a:any,b:any)=>b.published-a.published);
 const examSubjects=feed?.exam_subjects||[];
 const pendingArticles=articles?.pending||[];
 const maxVideoMinutes=feed?.max_video_minutes??240;
 const pending=videos.filter((e:any)=>!isPublished(e));
 const count=(kind:string)=>as.filter((s:any)=>s.kind===kind&&s.enabled).length;
 return <section className="dashboard-card daily-feed">
 <header className="home-card-heading feed-heading"><h2>每日信息</h2><div className="feed-heading-actions"><button type="button" className="home-action source-trigger" aria-haspopup="dialog" onClick={()=>setSourcesOpen(true)}>来源与更新范围</button><button className="home-action home-action-prominent" title="检查已订阅来源并处理队列；每个来源每天读取一次" disabled={sending||feed?.checking||articles?.checking} onClick={check}>{feed?.checking||articles?.checking?'正在更新…':'检查更新'}</button></div></header>
 <p className="muted">B站 {vs.filter((s:any)=>s.enabled).length} 位 · 公众号 {count('wechat')} 个 · 官网 {count('official')} 个</p>
 <div className="feed-toolbar">
  <div className="feed-tabs">
   <div className="feed-source-tabs" role="group" aria-label="资讯来源筛选">
    {[['all','全部'],['video','视频'],['wechat','公众号'],['official','官网'],['interest','常读']].map(([key,label])=><button key={key} aria-pressed={filter===key} className="home-tab" onClick={()=>{setFilter(key);setPage(1);}}>{label}</button>)}
   </div>
   <div ref={subjectMenu} className="feed-subject-filter">
    <button type="button" className="home-tab feed-subject-trigger" ref={subjectTrigger}
     aria-label={category==='all'?'筛选科目':'筛选科目，'+categoryLabels[category]} aria-expanded={subjectOpen}
     aria-controls="feed-subject-options" data-active={category!=='all'} onClick={()=>setSubjectOpen(open=>!open)}>
     {categoryLabels[category]}<ReaderIcon name="chevron"/>
    </button>
    <div id="feed-subject-options" className="feed-subject-options" role="group" aria-label="科目选项" hidden={!subjectOpen}>
     {categories.map(([key,label])=><button type="button" key={key} aria-pressed={category===key}
      onClick={()=>{setCategory(key);setPage(1);setSubjectOpen(false);subjectTrigger.current?.focus();}}>
      <span>{key==='all'?'全部科目':label}</span>{category===key&&<span aria-hidden="true">✓</span>}
     </button>)}
    </div>
   </div>
   <div className="reader-file-search feed-text-search"><ReaderIcon name="search"/>
    <input type="search" aria-label="搜索每日信息" placeholder="搜索信息" value={query}
     onChange={event=>{setQuery(event.target.value);setPage(1);}}/>
   </div>
  </div>
 </div>
 {filter==='interest'&&<p className="footnote">根据你点击过的来源筛选，官方信息始终保留。尚无点击时先展示官方信息；切换“全部”可恢复完整列表。</p>}
 {error&&<p role="alert" className="notice">{error}</p>}
 {sourcesOpen&&<Modal title="来源与更新范围" close={()=>setSourcesOpen(false)}
 description={`“检查更新”会检查订阅来源并处理待办队列。来源每天读取一次，结果处理后自动显示。普通内容保留近${feed?.lookback_days||7}天，官方内容保留本报考年度。多P视频只处理第一P，上限${maxVideoMinutes}分钟。`}>
 <div className="feed-sources">
 {error&&<p role="alert" className="notice">{error}</p>}
 {vs.map((s:any)=><div key={s.id} className="feed-source"><a href={`https://space.bilibili.com/${s.mid}`} target="_blank" rel="noreferrer">{s.name}</a><small>{s.exam_year}考研 · {s.enabled?'已订阅':'已暂停'} · {date(s.checked)}</small>{s.error&&<p>{s.error}</p>}<button className="quiet" onClick={async()=>{if(s.enabled)await api(`/videos/sources/${s.id}`,{method:'DELETE'});else await post('/videos/sources',{mid:s.mid,name:s.name,exam_year:s.exam_year});load();}}>{s.enabled?'暂停':'恢复'}</button></div>)}
 {as.map((s:any)=><div className="feed-source" key={s.id}><strong>{s.kind==='official'?'官网补充':s.official?'官方公众号':'公众号'} · {s.name}</strong><small>检查：{date(s.checked)} · 最近取得正文：{date(s.last_success)}</small><p>{s.message}</p></div>)}
 <form className="form-stack" onSubmit={async e=>{e.preventDefault();setSending(true);try{await post('/videos/sources',{mid,name:name||mid,exam_year:Number(year)});setMid('');setName('');await load();}catch(e:any){setError(e.message);}finally{setSending(false);}}}><label>添加B站UP主UID<input required value={mid} inputMode="numeric" onChange={e=>setMid(e.target.value)}/></label><label>显示名称<input value={name} onChange={e=>setName(e.target.value)} maxLength={120}/></label><label>招生年份<input type="number" min="2026" max="2030" value={year} onChange={e=>setYear(e.target.value)}/></label><button className="secondary" disabled={sending}>添加订阅</button></form>
 <form className="form-stack" onSubmit={async e=>{e.preventDefault();setSending(true);try{await post('/articles/wechat',{url:wxUrl});fastUntil.current=Date.now()+90000;setWxUrl('');h.notify('已提交公众号原文链接，读取状态见来源列表。');await load();}catch(e:any){setError(e.message);}finally{setSending(false);}}}><label>公众号文章原文链接<input required type="url" value={wxUrl} onChange={e=>setWxUrl(e.target.value)} placeholder="https://mp.weixin.qq.com/s/…"/></label><button className="secondary" disabled={sending}>读取并总结推文</button></form>
 </div></Modal>}
 {!filtered.length&&<div className="empty-state"><strong>当前筛选下没有消息</strong></div>}
 <div className="feed-list">{visible.map((e:any)=>{
  const isPinned=pinnedIds.has(e.kind+e.id);
  const done=!!pref(e).done;
  const completionLabel=e.official&&/报名|材料|确认|缴费|准考证|资格/.test(e.title)?'已办理':'已查看';
  const summary=e.kind==='video'?e.result.transcript_summary:e.result.summary;
  const problemContext=e.kind==='video'?mathProblemContext(e.title,summary||''):null;
  return <article key={e.kind+e.id} data-entry-id={e.kind+e.id} data-pinned={isPinned} className="feed-item">
   <div className="feed-meta">
    <span className="badge">{e.kind==='video'?'已关注 · B站':e.kind==='wechat'?(e.official?'官方公众号':'公众号'):'官网补充'}</span>
    {(e.categories||['other']).map((tag:string)=><span className="feed-subject-tag" data-category={tag} key={tag}>{categoryLabels[tag]}</span>)}
    <span>{e.source}</span><time>{date(e.published)}</time>
    <div className="feed-controls">
     {onExplain&&<button type="button" className="feed-explain" aria-label={'解读消息：'+e.title} title="解读这条消息"
      onClick={()=>onExplain({id:e.id,title:e.title,kind:e.kind==='video'?'video':'article'})}><ReaderIcon name="robot"/></button>}
     <button type="button" className="feed-icon completion" aria-label={completionLabel} aria-pressed={done} title={done?'取消'+completionLabel:'标记'+completionLabel} onClick={()=>action(e,done?'undo':'done')}>
      <svg viewBox="0 0 24 24" width="19" height="19" aria-hidden="true">
       <path d="m5 12.5 4.5 4.5L19 7.5" fill="none" stroke="currentColor" strokeWidth="3.4" strokeLinecap="round" strokeLinejoin="round"/>
      </svg>
     </button>
     <button type="button" className="feed-icon star pin-star-button" aria-label="置顶" aria-pressed={isPinned} title={isPinned?'取消置顶':'置顶'} onClick={()=>action(e,isPinned?'unpin':'pin')}><PinStar active={isPinned}/></button>
     <details className="feed-menu">
      <summary aria-label="更多操作" title="更多操作">⋯</summary>
      <div className="feed-menu-panel">
       <a href={e.url} target="_blank" rel="noreferrer" onClick={()=>action(e,'click')}>打开原文</a>
       <button type="button" onClick={async event=>{
        const menu=event.currentTarget.closest('details');
        try{await navigator.clipboard.writeText(e.url);menu?.removeAttribute('open');h.notify('已复制原文链接。');}
        catch{h.notify('复制失败，可打开原文后复制地址。');}
       }}>复制链接</button>
       {!e.official&&<>
        <button type="button" onClick={()=>action(e,'hide')}>隐藏此条</button>
        <button type="button" onClick={()=>action(e,'reduce')}>减少此来源</button>
       </>}
      </div>
     </details>
    </div>
   </div>
   <h3><a href={e.url} target="_blank" rel="noreferrer" onClick={()=>action(e,'click')}>{e.title} ↗</a></h3>
   {e.status!=='title_only'&&e.result.part_count>1&&<p className="footnote">仅总结第1P，共{e.result.part_count}P</p>}
   {e.status!=='title_only'&&(problemContext?<p className="feed-summary feed-problem-context">{problemContext}</p>:
    <FeedSummary text={summary||(e.kind==='video'?'暂无通过核验的字幕或语音摘要':'暂无正文摘要')}/>)}
   {(e.result.supplement_urls||[]).map((u:any)=><a className="feed-supplement" key={u.url} href={u.url} target="_blank" rel="noreferrer">官网原文 ↗</a>)}
  </article>;
 })}</div>
 {!!ordered.length&&<nav className="feed-pagination" aria-label="每日信息分页"><button className="secondary" disabled={currentPage===1} onClick={()=>changePage(currentPage-1)}>上一页</button><span aria-live="polite">第 {currentPage} / {totalPages} 页 · 共 {ordered.length} 条</span><button className="secondary" disabled={currentPage===totalPages} onClick={()=>changePage(currentPage+1)}>下一页</button></nav>}
 <div className="feed-secondary-sections">
 {!!pendingArticles.length&&<details className="feed-pending">
  <summary>文章未完成 · {pendingArticles.length} 条</summary>
  {pendingArticles.map((entry:any)=><div className="feed-source" key={entry.id}>
   <a href={entry.url} target="_blank" rel="noreferrer">{entry.title}</a>
   {!entry.url.startsWith('https://mp.weixin.qq.com/')&&<p>{entry.error||'等待正文读取'}</p>}
  </div>)}
 </details>}
 {!!pending.length&&<details className="feed-pending">
  <summary>处理中或未完成 · {pending.length} 条</summary>
  {pending.map((entry:any)=>{
   const error=entry.result?.error;
   const duration=entry.result?.duration;
   const canRetryDuration=duration>0&&duration<=maxVideoMinutes*60&&error?.includes('时长');
   const failureText=canRetryDuration?'已符合当前时长上限，可以重新处理。':error||entry.stage;
   return <div className="feed-source video-pending-entry" key={entry.id}>
   <a href={entry.url} target="_blank" rel="noreferrer">{entry.title}</a>
   <p>{entry.status==='failed'?failureText:entry.stage}</p>
   {entry.result?.has_verification&&<VerificationDetails id={entry.id} url={entry.url}/>}
   {entry.status==='failed'&&<button className="quiet" onClick={async()=>{
    try{await post(`/videos/${entry.id}/retry`,{});await check();}
    catch(err:any){h.notify(err.message);}
   }}>重新处理</button>}
   </div>;
  })}
 </details>}
 {!!offSubject.length&&<details className="feed-pending">
  <summary>不符合初试科目 · {offSubject.length} 条</summary>
  {!!examSubjects.length&&<p className="footnote">目标科目为{examSubjects.join('、')}。按标题筛选。</p>}
  {offSubject.map((entry:any)=><div className="feed-source" key={entry.kind+entry.id}>
   <a href={entry.url} target="_blank" rel="noreferrer">{entry.title}</a>
   <p>{(entry.categories||[]).map((tag:string)=><span className="feed-subject-tag" data-category={tag} key={tag}>{categoryLabels[tag]}</span>)} {entry.reason}</p>
  </div>)}
 </details>}
 <details className="feed-hidden"><summary>信息偏好与已隐藏内容 · {hidden.length} 条</summary><p className="footnote">按原文点击记录显示常读来源；普通内容可隐藏或减少来源。官方事项不因偏好被隐藏，时间顺序保持不变。</p>{!!interests.length&&<p className="interest-hint">常读来源：{interests.map(([name,n]:any)=>name+'（'+n+'次）').join('、')}</p>}{hidden.map((e:any)=><div className="feed-source" key={e.kind+e.id}><strong>{e.title}</strong><button className="quiet" onClick={()=>action(e,'restore')}>恢复此条</button>{(prefs._reduced_sources||[]).includes(e.source_id)&&<button className="quiet" onClick={()=>action(e,'unreduce')}>恢复来源</button>}</div>)}<button className="quiet" onClick={async()=>{try{setPrefs(await api('/home/preferences',{method:'DELETE'}));}catch(e:any){h.notify(e.message);}}}>重置兴趣与隐藏偏好</button></details>
 </div>
 </section>;
}


const clockTime = String.raw`(?:[01]?\d|2[0-3])(?:[:：][0-5]\d(?:[:：][0-5]\d)?|\s*(?:时|点)(?:半|\s*[0-5]?\d分)?)`;
const calendarDate = String.raw`(?:(?:\d{4}\s*年\s*)?(?:\d{1,2}\s*月(?:\s*(?:\d{1,2}\s*[日号]|[上中下]旬|初|底))?|\d{1,2}\s*[日号])|\d{4}[-/.]\d{1,2}[-/.]\d{1,2})`;
const timeOrDate = String.raw`(?:${calendarDate}(?:\s*(?:上午|下午|晚间?)?\s*${clockTime})?|(?:上午|下午|晚间?)?\s*${clockTime}|[本下]周[一二三四五六日天]|周[一二三四五六日天]|今天|明天|后天|考前)`;
const quantity = String.raw`\d+(?:\.\d+)?(?:\s*[-–—～~至到]\s*\d+(?:\.\d+)?)?\s*(?:%|％|小时|分钟|工作日|天|周|名|人|分(?!钟)|元)`;
const importantSummaryText = new RegExp(String.raw`((?:${timeOrDate})(?:\s*[-–—～~至到]\s*(?:${timeOrDate}))?\s*(?:截止|前|后)?|${quantity})`, 'g');

function FeedSummary({text}:{text:string}){
 const plainText=formatFeedSummary(text);
 return <p className="feed-summary">{plainText.split(importantSummaryText).map((part,index)=>
  index%2===1?<strong key={index}>{part}</strong>:part
 )}</p>;
}

function VerificationDetails({id,url}:{id:string;url:string}){
 const [verification,setVerification]=useState<any>(null),[error,setError]=useState('');
 const pending=useRef(false);
 const rejected=verification?.rejected||[];
 return <details className="verification-details" onToggle={event=>{
  if(!event.currentTarget.open||verification||pending.current)return;
  pending.current=true;setError('');
  api('/videos/'+id+'/verification').then(setVerification).catch(err=>setError(err.message)).finally(()=>{pending.current=false;});
 }}>
  <summary>核验依据</summary>
  {!verification?<p role={error?'alert':'status'}>{error||'正在读取核验依据…'}</p>:<>
  <p>{verification.rechecked?'用留存文字重新提取并核验。':'摘要发布前的核验。'}{verification.basis&&`文字来源：${verification.basis}。`}</p>
  {verification.note&&<p>{verification.note}</p>}
  {rejected.map((point:any,index:number)=><div key={index} className="verification-point">
   <p><strong>未采用的候选：</strong>{point.text}</p>
   <blockquote>{point.quote}</blockquote>
   <p>{point.kind==='frame_ocr'?'画面文字':'字幕或转写'} · <a href={`${url}&t=${Math.floor(point.from)}`} target="_blank" rel="noreferrer">{Math.floor(point.from)}–{Math.ceil(point.to)} 秒 ↗</a></p>
   <p><strong>核验理由：</strong>{point.reason}</p>
  </div>)}
  </>}
 </details>;
}
