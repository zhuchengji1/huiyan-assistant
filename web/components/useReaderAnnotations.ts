'use client';

import {useEffect,useState} from 'react';
import type {Box} from './readerTypes';
import {publicPath} from './paths';

export type TextMarkStyle={font_size:number;color:string;bold:boolean};
export const defaultTextMarkStyle:TextMarkStyle={font_size:18,color:'#172949',bold:false};
export type PositionedMark=({type:'frame';color:string;width:2|4|6|8}|
  ({type:'text';text:string;finished?:boolean}&Partial<TextMarkStyle>))&{box:Box;block?:string|null};
export type ReaderMark=PositionedMark|{type:'memo';text:string};
type Marks=Record<string,ReaderMark>;
type Edit={value:ReaderMark|null;token:string};
type Status='loading'|'pending'|'saved'|'offline'|'error';
const root='huiyan-mark|';
const jobs=new Map<string,Promise<void>>();
const timers=new Map<string,ReturnType<typeof setTimeout>>();

function endpoint(did:string,scope:string,key?:string){
  return publicPath('/api/documents/'+did+'/reading/annotations/'+scope+(key?'/'+key:''));
}

function storageKeys(prefix:string){
  return Array.from({length:localStorage.length},(_,i)=>localStorage.key(i))
    .filter((key):key is string=>!!key?.startsWith(prefix));
}

function pending(prefix:string){
  return storageKeys(prefix).flatMap(key=>{
    const id=key.slice(prefix.length);
    if(!id||id==='cache'||id.includes('|'))return [];
    try{
      const edit=JSON.parse(localStorage.getItem(key)||'null') as Edit|null;
      return edit?[{id,key,edit}]:[];
    }catch{return [];}
  });
}

function cached(prefix:string):Marks{
  let result:Marks={};
  try{result=JSON.parse(localStorage.getItem(prefix+'cache')||'{}');}catch{}
  for(const {id,edit} of pending(prefix)){
    if(edit.value)result[id]=edit.value;else delete result[id];
  }
  return result;
}

function savePending(prefix:string,did:string,scope:string){
  const running=jobs.get(prefix);
  if(running)return running;
  const job=(async()=>{
    for(const {id,key,edit} of pending(prefix)){
      const response=await fetch(endpoint(did,scope,id),{method:'PUT',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({value:edit.value}),signal:AbortSignal.timeout(8000)});
      if(!response.ok)throw new Error('同步失败');
      let base:Marks={};
      try{base=JSON.parse(localStorage.getItem(prefix+'cache')||'{}');}catch{}
      if(edit.value)base[id]=edit.value;else delete base[id];
      localStorage.setItem(prefix+'cache',JSON.stringify(base));
      const current=JSON.parse(localStorage.getItem(key)||'null') as Edit|null;
      if(current?.token===edit.token)localStorage.removeItem(key);
    }
  })().finally(()=>jobs.delete(prefix));
  jobs.set(prefix,job);
  return job;
}

export function useReaderAnnotations(student:string|null,did:string,version:number,scope:string,enabled:boolean,pageCount:number,neighbors=true){
  const prefix=root+student+'|'+did+'|'+version+'|';
  const [values,setValues]=useState<Record<string,Marks>>({});
  const [statuses,setStatuses]=useState<Record<string,Status>>({});
  const active=scope==='article'||!neighbors?[scope]:Array.from({length:3},(_,i)=>Number(scope.slice(1))+i-1)
    .filter(page=>page>=1&&page<=pageCount).map(page=>'p'+page);
  const scoped=(target:string)=>prefix+target+'|';
  const show=(target:string,value:Marks)=>setValues(current=>({...current,[target]:value}));
  const status=(target:string,value:Status)=>setStatuses(current=>({...current,[target]:value}));

  useEffect(()=>{
    if(!enabled||!student)return;
    let live=true;
    const fetchMarks=async(target:string)=>{
      const key=scoped(target);
      try{
        const local=cached(key);
        if(live)show(target,local);
        await savePending(key,did,target);
        const before=localStorage.getItem(key+'cache');
        const response=await fetch(endpoint(did,target),{cache:'no-store',signal:AbortSignal.timeout(8000)});
        if(!response.ok)throw new Error('读取失败');
        const remote:Marks=await response.json();
        // An acknowledged write can finish while a GET is in flight.
        if(jobs.has(key))await jobs.get(key);
        if(before===localStorage.getItem(key+'cache'))localStorage.setItem(key+'cache',JSON.stringify(remote));
        if(live){show(target,cached(key));status(target,pending(key).length?'pending':'saved');}
      }catch{if(live)status(target,'offline');}
    };
    const refresh=()=>{
      for(const target of active)void fetchMarks(target);
      const userPrefix=root+student+'|';
      const queued=new Set(storageKeys(userPrefix).filter(key=>!key.endsWith('|cache')).map(key=>key.slice(0,key.lastIndexOf('|')+1)));
      for(const key of queued){
        if(active.some(target=>key===scoped(target)))continue;
        const [, , documentId, , target]=key.split('|');
        void savePending(key,documentId,target).catch(()=>{});
      }
    };
    refresh();
    const timer=setInterval(()=>{if(!document.hidden)refresh();},15000);
    window.addEventListener('online',refresh);
    return()=>{live=false;clearInterval(timer);window.removeEventListener('online',refresh);};
  },[student,did,version,scope,enabled,pageCount,neighbors]);

  function set(target:string,id:string,value:ReaderMark|null){
    const key=scoped(target);
    if(!enabled||!student)return false;
    try{
      localStorage.setItem(key+id,JSON.stringify({value,token:crypto.randomUUID()}));
      show(target,cached(key));status(target,'pending');
    }catch{
      status(target,'error');return false;
    }
    clearTimeout(timers.get(key));
    const sync=async()=>{
      timers.delete(key);
      try{
        await savePending(key,did,target);
        if(pending(key).length){timers.set(key,setTimeout(sync,500));return;}
        show(target,cached(key));status(target,'saved');
      }catch{status(target,'offline');}
    };
    timers.set(key,setTimeout(sync,480));
    return true;
  }

  function getLatest(target:string){
    try{return cached(scoped(target));}catch{return values[target]||{};}
  }

  return {get:(target:string)=>values[target]||{},getLatest,set,status:statuses[scope]||'loading'};
}
