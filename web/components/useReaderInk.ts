'use client';

import {useEffect,useRef,useState} from 'react';
import {publicPath} from './paths';

export type InkTool='pen'|'marker'|'eraser'|'lasso';
export type InkPoint=[number,number,number];
export type InkStroke={id:string;tool:'pen'|'marker';color:string;width:number;points:InkPoint[]};
export type InkEdit={put:InkStroke[];remove:string[]};
export type InkSettings={tool:InkTool|null;color:string;width:number;finger:boolean};
type Page={revision:number;strokes:InkStroke[]};
type Pending=InkEdit&{id:string};
type Draft={base:Page;pending:Pending[]};
type History={undo:{forward:InkEdit;back:InkEdit}[];redo:{forward:InkEdit;back:InkEdit}[]};
type Status='loading'|'saved'|'pending'|'offline'|'error';
const emptyPage:Page={revision:0,strokes:[]};
const emptyDraft:Draft={base:emptyPage,pending:[]};
let database:Promise<IDBDatabase>|undefined;
const syncing=new Map<string,Promise<Draft>>();

function openDatabase(){
  if(!database)database=new Promise<IDBDatabase>((resolve,reject)=>{
    const request=indexedDB.open('huiyan-reader-ink',1);
    request.onupgradeneeded=()=>request.result.createObjectStore('pages');
    request.onsuccess=()=>resolve(request.result);
    request.onerror=()=>reject(request.error);
  }).catch(error=>{database=undefined;throw error;});
  return database;
}

async function localDraft(key:string,change?:(value:Draft)=>Draft):Promise<Draft>{
  const db=await openDatabase();
  return new Promise((resolve,reject)=>{
    const transaction=db.transaction('pages',change?'readwrite':'readonly');
    const store=transaction.objectStore('pages'),request=store.get(key);
    let value=emptyDraft;
    request.onsuccess=()=>{
      value=(request.result as Draft|undefined)||emptyDraft;
      if(change){value=change(value);store.put(value,key);}
    };
    transaction.oncomplete=()=>resolve(value);
    transaction.onabort=transaction.onerror=()=>reject(transaction.error);
  });
}

async function pendingPages(student:string){
  const db=await openDatabase();
  return new Promise<string[]>((resolve,reject)=>{
    const request=db.transaction('pages').objectStore('pages').getAllKeys();
    request.onsuccess=()=>resolve(request.result.filter((key):key is string=>typeof key==='string'&&key.startsWith(student+':')));
    request.onerror=()=>reject(request.error);
  });
}

function apply(strokes:InkStroke[],operations:InkEdit[]){
  const list=new Map(strokes.map(stroke=>[stroke.id,stroke]));
  for(const operation of operations){
    for(const id of operation.remove)list.delete(id);
    for(const stroke of operation.put)list.set(stroke.id,stroke);
  }
  return [...list.values()];
}

async function synchronize(key:string,url:string){
  const existing=syncing.get(key);
  if(existing)return existing;
  const job=(async()=>{
    for(let attempt=0;attempt<3;attempt++){
      const response=await fetch(url,{cache:'no-store',signal:AbortSignal.timeout(8000)});
      if(!response.ok)throw new Error('读取笔迹失败');
      const remote:Page=await response.json();
      const draft=await localDraft(key,value=>({...value,base:remote}));
      if(!draft.pending.length)return draft;
      const update=await fetch(url,{method:'PUT',headers:{'Content-Type':'application/json'},signal:AbortSignal.timeout(12000),
        body:JSON.stringify({revision:remote.revision,strokes:apply(remote.strokes,draft.pending)})});
      if(update.status===409)continue;
      if(!update.ok)throw new Error(update.status===422?'本页笔迹容量已满':'同步笔迹失败');
      const base:Page=await update.json(),confirmed=new Set(draft.pending.map(op=>op.id));
      return localDraft(key,value=>({base,pending:value.pending.filter(op=>!confirmed.has(op.id))}));
    }
    throw new Error('同步冲突，请重试');
  })().finally(()=>syncing.delete(key));
  syncing.set(key,job);
  return job;
}

export function useReaderInk(student:string|null,did:string,version:number,page:number,enabled:boolean){
  const key=student?student+':'+did+':'+version+':'+page:'';
  const url=publicPath('/api/documents/'+did+'/pages/'+page+'/ink');
  const [state,setState]=useState<{key:string;draft:Draft;status:Status}>({key:'',draft:emptyDraft,status:'loading'});
  const [busy,setBusy]=useState(false);
  const history=useRef(new Map<string,History>());
  const activeKey=useRef(key);
  activeKey.current=key;
  const present=state.key===key;
  const current=present?state.draft:emptyDraft;
  const actions=history.current.get(key);
  const strokes=apply(current.base.strokes,current.pending);

  useEffect(()=>{
    if(!enabled||!key)return;
    let live=true;
    const refresh=async()=>{
      if(student){
        void pendingPages(student).then(async keys=>{
          for(const cachedKey of keys){
            if(!live||cachedKey===key)continue;
            const draft=await localDraft(cachedKey);
            if(!draft.pending.length)continue;
            const [,documentId,,number]=cachedKey.split(':');
            const cachedUrl=publicPath('/api/documents/'+documentId+'/pages/'+number+'/ink');
            await synchronize(cachedKey,cachedUrl).catch(()=>{});
          }
        }).catch(()=>{});
      }
      try{
        const local=await localDraft(key);
        if(!live)return;
        setState({key,draft:local,status:local.pending.length?'pending':'saved'});
        const next=await synchronize(key,url);
        if(live)setState({key,draft:next,status:next.pending.length?'pending':'saved'});
      }catch{
        if(live)setState(value=>({key,draft:value.key===key?value.draft:emptyDraft,status:'offline'}));
      }
    };
    void refresh();
    const timer=setInterval(refresh,12000);
    window.addEventListener('online',refresh);
    return()=>{live=false;clearInterval(timer);window.removeEventListener('online',refresh);};
  },[key,url,enabled,student]);

  async function commit(edit:InkEdit,mode:'new'|'undo'|'redo'='new'){
    if(!enabled||!key||busy||(!edit.put.length&&!edit.remove.length))return false;
    const ids=new Set([...edit.put.map(stroke=>stroke.id),...edit.remove]);
    const back={put:strokes.filter(stroke=>ids.has(stroke.id)),remove:[...ids].filter(id=>!strokes.some(stroke=>stroke.id===id))};
    setBusy(true);
    try{
      const next=await localDraft(key,value=>({...value,pending:[...value.pending,{...edit,id:crypto.randomUUID()}]}));
      let records=history.current.get(key);
      if(!records){records={undo:[],redo:[]};history.current.set(key,records);}
      if(mode==='new'){records.undo.push({forward:edit,back});if(records.undo.length>80)records.undo.shift();records.redo=[];}
      if(mode==='undo'){const entry=records.undo.pop();if(entry)records.redo.push(entry);}
      if(mode==='redo'){const entry=records.redo.pop();if(entry)records.undo.push(entry);}
      if(activeKey.current===key)setState({key,draft:next,status:'pending'});
      void synchronize(key,url).then(draft=>{
        if(activeKey.current===key)setState({key,draft,status:draft.pending.length?'pending':'saved'});
      }).catch(()=>{
        if(activeKey.current===key)setState(value=>({...value,status:'offline'}));
      });
      return true;
    }catch{
      if(activeKey.current===key)setState(value=>({...value,status:'error'}));
      return false;
    }finally{setBusy(false);}
  }

  return {strokes,commit,status:present?state.status:'loading',busy,
    canUndo:!!actions?.undo.length,canRedo:!!actions?.redo.length,
    undo:()=>{const entry=actions?.undo.at(-1);if(entry)void commit(entry.back,'undo');},
    redo:()=>{const entry=actions?.redo.at(-1);if(entry)void commit(entry.forward,'redo');}};
}
