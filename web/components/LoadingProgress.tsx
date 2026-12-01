'use client';
import {useEffect,useState} from 'react';

export function LoadingRing({label,value,max=1}:{label:string;value?:number;max?:number}){
 const determinate=value!==undefined,percent=determinate?Math.max(0,Math.min(100,value/(max>0?max:1)*100)):undefined;
 return <span className={'huiyan-loading-ring'+(!determinate?' is-spinning':'')} role={determinate?'progressbar':'img'} aria-label={label} aria-valuemin={determinate?0:undefined} aria-valuemax={determinate?100:undefined} aria-valuenow={percent} aria-valuetext={determinate?label:undefined}>
  <svg viewBox="0 0 24 24" aria-hidden="true"><circle className="ring-track" cx="12" cy="12" r="9"/><circle className="ring-fill" cx="12" cy="12" r="9" pathLength="100" strokeDasharray={determinate?'100':'25 75'} strokeDashoffset={determinate?100-percent!:0}/></svg>
 </span>;
}
export default function LoadingProgress({label,value,max=1}:{label:string;value?:number;max?:number}){
 const [visible,setVisible]=useState(false);
 useEffect(()=>{const timer=setTimeout(()=>setVisible(true),1000);return()=>clearTimeout(timer);},[]);
 return <div className="huiyan-loading-progress" role="status">{visible&&<LoadingRing label={label} value={value} max={max}/>}<span>{label}</span></div>;
}
