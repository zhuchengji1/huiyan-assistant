'use client';
import {publicPath} from './paths';

import {useEffect,useRef} from 'react';
let markdown:Promise<void>|undefined;
let formulas:Promise<void>|undefined;
const mathPattern = /\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\$[^$\n]+?\$|\\\([^\n]+?\\\)/;

function loadScript(path:string){
 return new Promise<void>(done=>{
  const script=document.createElement('script');
  script.src=publicPath(path);script.onload=()=>done();script.onerror=()=>done();
  document.head.append(script);
 });
}

function libraries(text:string){
 markdown??=loadScript('/vendor/marked.umd.js');
 if(!mathPattern.test(text))return markdown;
 if(!formulas){
  const css=document.createElement('link');
  css.rel='stylesheet';css.href=publicPath('/vendor/katex/katex.min.css');document.head.append(css);
  formulas=loadScript('/vendor/katex/katex.min.js');
 }
 return Promise.all([markdown,formulas]);
}
export default function RichText({text,onCitation,citationNumbers}:{text:string;onCitation?:(n:number)=>void;citationNumbers?:number[]}){
 const root=useRef<HTMLDivElement>(null);
 useEffect(()=>{let cancelled=false;libraries(text).then(()=>{if(cancelled||!root.current)return;const template=document.createElement('template');const marked=(window as any).marked;const math:string[]=[];const protectedText=text.replace(/\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([^\n]+?\\\)/g,value=>{math.push(value);return 'HUIYANMATHTOKEN'+(math.length-1)+'END';});template.innerHTML=marked?marked.parse(protectedText,{gfm:true,breaks:true}):'';if(!marked){root.current.textContent=text;return;}
 const allowed=new Set('P BR STRONG EM DEL S BLOCKQUOTE UL OL LI PRE CODE H1 H2 H3 H4 H5 H6 HR TABLE THEAD TBODY TR TH TD A'.split(' '));
 for(const node of [...template.content.querySelectorAll('*')]){if(!allowed.has(node.tagName)){node.replaceWith(document.createTextNode(node.textContent||''));continue;}const href=node.getAttribute('href');for(const attr of [...node.attributes])node.removeAttribute(attr.name);if(node.tagName==='A'&&href){try{const url=new URL(href,location.origin);if(['http:','https:'].includes(url.protocol)){node.setAttribute('href',url.href);node.setAttribute('target','_blank');node.setAttribute('rel','noopener noreferrer');}}catch{}}}
 const walker=document.createTreeWalker(template.content,NodeFilter.SHOW_TEXT);const nodes:Text[]=[];while(walker.nextNode())if(!walker.currentNode.parentElement?.closest('code,pre')){const current=walker.currentNode as Text;current.textContent=current.textContent?.replace(/HUIYANMATHTOKEN(\d+)END/g,(_,n)=>math[Number(n)]||'')||'';if(onCitation&&citationNumbers&&!current.parentElement?.closest('a'))current.textContent=current.textContent.replace(/\[(\d+)\]/g,(raw,n)=>citationNumbers.includes(Number(n))?'【证据 '+n+'】':raw);nodes.push(current);}
 for(const node of nodes){const regex=/【证据\s*(\d+)】|\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]|\$([^$\n]+?)\$|\\\(([^\n]+?)\\\)/g;let end=0,match;const fragment=document.createDocumentFragment();let changed=false;while((match=regex.exec(node.textContent||''))){changed=true;fragment.append(document.createTextNode(node.textContent!.slice(end,match.index)));if(match[1]&&onCitation&&(!citationNumbers||citationNumbers.includes(Number(match[1])))){const button=document.createElement('button');button.type='button';button.className='citation-chip';button.textContent=match[1];button.setAttribute('aria-label','查看证据'+match[1]);const number=Number(match[1]);button.onclick=()=>onCitation?.(number);fragment.append(button);}else if(match[1]){fragment.append(document.createTextNode(match[0]));}else{const span=document.createElement('span');const katex=(window as any).katex;try{katex?.render(match[2]||match[3]||match[4]||match[5],span,{displayMode:!!(match[2]||match[3]),throwOnError:false,trust:false,maxExpand:1000});if(!katex)span.textContent=match[0];}catch{span.textContent=match[0];}fragment.append(span);}end=regex.lastIndex;}if(changed){fragment.append(document.createTextNode(node.textContent!.slice(end)));node.replaceWith(fragment);}}
 root.current.replaceChildren(template.content);
 });return()=>{cancelled=true;};},[text,onCitation,citationNumbers]);
 return <div className="rich-text" ref={root}>{text}</div>;
}
