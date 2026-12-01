'use client';
import {useRef,useState} from 'react';
import {api} from './Hub';
import ReaderIcon from './ReaderIcons';
import {LoadingRing} from './LoadingProgress';

type PromptFile={id:string;name:string;characters:number;image:boolean};
export function usePromptFiles(){
 const [files,setFiles]=useState<PromptFile[]>([]),[uploading,setUploading]=useState(false),[error,setError]=useState('');
 const input=useRef<HTMLInputElement>(null);
 const clear=()=>setFiles([]);
 const badges=<>{!!files.length&&<div className="prompt-file-badges">{files.map(file=><span key={file.id} title={file.image?'图片将随本次提问发送':file.characters+' 字已读取'}><ReaderIcon name="notes"/><span>{file.name}</span><button type="button" aria-label={'移除附件 '+file.name} disabled={uploading} onClick={()=>setFiles(old=>old.filter(item=>item.id!==file.id))}><ReaderIcon name="close"/></button></span>)}</div>}{uploading&&<div className="prompt-file-status" role="status"><LoadingRing label="正在读取附件"/>正在读取附件…</div>}{error&&<div className="prompt-file-error" role="alert">{error}</div>}</>;
 const button=<div className="prompt-file-add"><input type="file" ref={input} multiple hidden accept=".png,.jpg,.jpeg,.webp,.txt,.md,.csv,.json,.pdf,.docx" onChange={async event=>{
  const selected=Array.from(event.target.files||[]);event.target.value='';setError('');
  if(selected.length+files.length>3){setError('每次最多 3 个附件');return;}
  if(selected.some(file=>file.size>2*1024*1024)){setError('每个附件最多 2 MB');return;}
  setUploading(true);try{for(const file of selected){const body=new FormData();body.append('file',file);const saved=await api('/prompt-files',{method:'POST',body});setFiles(old=>[...old,saved]);}}catch(error){setError((error as Error).message);}finally{setUploading(false);}
 }}/><button type="button" aria-label="添加图片或文件" title="添加图片或小文件，每个最多 2 MB，最多 3 个" disabled={uploading||files.length>=3} onClick={()=>input.current?.click()}><svg aria-hidden="true" viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"><path d="M12 5v14M5 12h14"/></svg></button></div>;
 return {files,ids:files.map(file=>file.id),uploading,badges,button,clear};
}
