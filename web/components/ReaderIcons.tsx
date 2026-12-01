import {ReactNode} from 'react';

const shapes:Record<string,ReactNode>={
  eye:<><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/></>,
  sidebar:<><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16m3-11 3 3-3 3"/></>,
  filter:<><path d="M4 6h16M7 12h10m-7 6h4"/><circle cx="8" cy="6" r="1.5" fill="currentColor"/><circle cx="16" cy="12" r="1.5" fill="currentColor"/></>,
  library:<><path d="M3 6a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M3 10h18"/></>,
  outline:<><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16m3-11h5m-5 5h5"/></>,
  notes:<><path d="M6 3h12a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zM8 8h8m-8 4h8m-8 4h5"/></>,
  write:<><path d="M13 5H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-7"/><path d="m10 14 1-4 7-7a2 2 0 0 1 3 3l-7 7zM17 4l3 3"/></>,
  highlight:<><path d="m8 13 8-8a2 2 0 0 1 3 0l1 1a2 2 0 0 1 0 3l-8 8-4-4Zm1 1-3 3 2 2 3-3M4 21h16"/><path d="m13 8 4 4"/></>,
  text:<><path d="M4 8V4h16v4M12 4v16m-4 0h8"/></>,
  excerpt:<><rect x="7" y="5" width="13" height="16" rx="2"/><path d="M16 5V4a1 1 0 0 0-1-1H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h2m4-9h5m-5 4h5"/></>,
  crop:<><path d="M9 3H5a2 2 0 0 0-2 2v4m12-6h4a2 2 0 0 1 2 2v4M3 15v4a2 2 0 0 0 2 2h4m12-6v4a2 2 0 0 1-2 2h-4"/><path d="M9 12h6m-3-3v6"/></>,
  pen:<><path d="m4 20 4.4-1 11-11-3.4-3.4-11 11L4 20zm10.5-14 3.5 3.5M4 20h16"/></>,
  eraser:<><path d="m4 12 9-9 7 7-9 9H7l-3-3a3 3 0 0 1 0-4zm4-4 8 8m-5 3h10"/></>,
  lasso:<><path d="M6 15a8 6 0 1 1 5 1.5c-2 3-3 4-5 3.5-3-.6-2-4 1-4l4 .5" strokeDasharray="3 2"/></>,
  undo:<path d="M9 5 4 10l5 5m-5-5h10a5 5 0 0 1 0 10h-2"/>,
  redo:<path d="m15 5 5 5-5 5m5-5H10a5 5 0 0 0 0 10h2"/>,
  topic:<><path d="M4 7h16v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2zM3 3h18v4H3z"/><path d="M9 13h6m-3-3v6"/></>,
  focus:<><path d="M8 4H4v4m12-4h4v4M4 16v4h4m12-4v4h-4"/><rect x="8" y="8" width="8" height="8" rx="2"/></>,
  exitFocus:<path d="M4 8h4V4m12 4h-4V4M8 20v-4H4m12 4v-4h4"/>,
  robot:<><path d="M12 3v3m-7 7H3m16 0h2"/><circle cx="12" cy="2.5" r="1.3" fill="currentColor" stroke="none"/><rect x="5" y="6" width="14" height="13" rx="4"/><circle cx="9" cy="11.5" r="1.15" fill="currentColor" stroke="none"/><circle cx="15" cy="11.5" r="1.15" fill="currentColor" stroke="none"/><path d="M10 15c1 .9 3 .9 4 0"/></>,
  upload:<path d="M12 16V4m-5 5 5-5 5 5M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4"/>,
  account:<><circle cx="12" cy="8" r="3.5"/><path d="M5 20v-1a7 7 0 0 1 14 0v1"/></>,
  help:<><path d="M9 8a3 3 0 1 1 4.4 2.7c-1.4.7-1.4 1.8-1.4 3.3"/><circle cx="12" cy="18" r=".8" fill="currentColor" stroke="none"/></>,
  close:<path d="m6 6 12 12M18 6 6 18"/>,
  search:<><circle cx="10.5" cy="10.5" r="5.5"/><path d="m15 15 5 5"/></>,
  history:<path d="M3 12a9 9 0 1 1 3 6.7M3 12V6m0 6h6m3-5v5l3 2"/>,
  chevron:<path d="m9 6 6 6-6 6"/>,
};

export default function ReaderIcon({name}:{name:keyof typeof shapes}){
  return <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">{shapes[name]}</svg>;
}

