'use client';
import {useState} from 'react';
import {publicPath} from './paths';

export default function QualityEvidenceImage({run,caseId,evidence}:{run:string;caseId:string;evidence:any}){
 const [loaded,setLoaded]=useState(false),[failed,setFailed]=useState(false);
 if(!evidence.document_id)return <p className="eval-footnote">此来源没有原页图片，请打开上方原文链接。</p>;
 const query=new URLSearchParams({run,case:caseId,evidence_id:evidence.evidence_id});
 const src=publicPath('/api/admin/quality/evidence-image?'+query.toString());
 return <div className="quality-original-page">
  {!loaded&&!failed&&<p className="quality-image-loading" role="status"><span className="eval-spinner"/>正在加载原页…</p>}
  {failed?<p className="notice error" role="alert">原页图片暂时无法加载，请打开上方资料链接查看。</p>:<a href={src} target="_blank" rel="noreferrer" title="在新标签页放大原页"><img src={src} alt={evidence.title+' · 原始第'+evidence.physical_page+'页'} onLoad={()=>setLoaded(true)} onError={()=>setFailed(true)}/></a>}
 </div>;
}
