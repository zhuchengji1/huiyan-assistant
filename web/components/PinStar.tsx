import {useId} from 'react';

export default function PinStar({active}:{active:boolean}){
 const gradient=useId();
 return <svg viewBox="0 0 24 24" width="19" height="19" aria-hidden="true">
  <defs><linearGradient id={gradient} x2=".35" y2="1">
   <stop stopColor="#fff48a"/><stop offset="1" stopColor="#ffb72c"/>
  </linearGradient></defs>
  <path d="m12 2.5 2.85 5.78 6.38.93-4.62 4.5 1.09 6.36L12 17.07l-5.7 3 1.09-6.36-4.62-4.5 6.38-.93z"
   fill={active?`url(#${gradient})`:'none'} stroke={active?'#d88809':'currentColor'} strokeWidth="1.5" strokeLinejoin="round"/>
  {active&&<path d="m12 5.7 1.45 2.94" fill="none" stroke="#fff" strokeWidth="1.35" strokeLinecap="round"/>}
 </svg>;
}

