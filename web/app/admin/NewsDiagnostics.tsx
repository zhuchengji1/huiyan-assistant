'use client';
import {useState} from 'react';

type Step = {stage:string;status:string;detail?:string};
type Rejection = {text:string;quote:string;reason:string;from:number;to:number};
type Item = {id:string;kind:string;source:string;title:string;published:number;status:string;failure_stage?:string;error?:string;has_issue:boolean;trace:Step[];rejections:Rejection[]};
type Source = {id:string;name:string;kind:string;checked:number;enabled:boolean;stage:string;message:string;failed:boolean};
const date = (stamp:number) => stamp ? new Date(stamp*1000).toLocaleString('zh-CN') : '—';

export default function NewsDiagnostics({data}:{data:{sources:Source[];items:Item[]}}) {
 const [onlyIssues,setOnlyIssues] = useState(true);
 const [query,setQuery] = useState('');
 const needle = query.trim().toLocaleLowerCase();
 const items = data.items.filter(item => (!onlyIssues || item.has_issue)
  && [item.title,item.kind,item.source,item.failure_stage,item.error].some(value=>value?.toLocaleLowerCase().includes(needle)));
 return <div className="news-diagnostics">
  <section className="panel">
   <h2>消息处理诊断</h2>
   <p className="muted">旧任务仅显示当时留下的记录。展示状态按首页规则推算。</p>
   <div className="news-diagnostic-controls">
    <input type="search" aria-label="搜索资讯诊断" value={query} onChange={event=>setQuery(event.target.value)} placeholder="搜索标题、来源或失败阶段"/>
    <label><input type="checkbox" checked={onlyIssues} onChange={event=>setOnlyIssues(event.target.checked)}/>只看异常</label>
   </div>
   {items.length ? <div className="table-scroll"><table>
    <thead><tr><th>消息</th><th>展示状态</th><th>处理记录</th></tr></thead>
    <tbody>{items.map(item=><tr key={item.id}>
     <td><strong>{item.title}</strong><div className="muted">{item.kind} · {item.source} · {date(item.published)}</div></td>
     <td><span className="badge">{item.status}</span>{item.failure_stage&&<p className="error">{item.failure_stage}</p>}</td>
     <td><details><summary>{item.error||'查看阶段'}</summary>
      <ol>{item.trace.map((step,index)=><li key={index}><strong>{step.stage} · {step.status}</strong>{step.detail&&<p>{step.detail}</p>}</li>)}</ol>
      {item.rejections.map((entry,index)=><div key={index} className="verification-point">
       <p>{Math.floor(entry.from)}–{Math.ceil(entry.to)} 秒 · {entry.text}</p><blockquote>{entry.quote}</blockquote><p>{entry.reason}</p>
      </div>)}
     </details></td>
    </tr>)}</tbody>
   </table></div> : <p className="muted">没有符合筛选条件的消息。</p>}
  </section>
  <section className="panel"><h2>来源检查</h2>
   {data.sources.length ? <div className="table-scroll"><table><thead><tr><th>来源</th><th>检查时间</th><th>处理结果</th></tr></thead>
    <tbody>{data.sources.map(source=><tr key={source.id}><td>{source.kind} · {source.name}{!source.enabled&&'（已暂停）'}</td>
     <td>{date(source.checked)}</td><td className={source.failed?'error':''}>{source.stage} · {source.message}</td></tr>)}</tbody>
   </table></div> : <p className="muted">暂无资讯来源。</p>}
  </section>
 </div>;
}
