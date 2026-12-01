import './globals.css';
import './responsive.css';
import './student-entry.css';
import { HubProvider, Shell } from '../components/Hub';
import type { Metadata } from 'next';
export const metadata: Metadata = { title: '慧研助手 · 让每一次学习有所依据', description: '目标、对话、资料与练习，连接你的备考过程。' };
export default function Layout({children}:{children:React.ReactNode}) {
  return <html lang="zh-CN" suppressHydrationWarning><head><script dangerouslySetInnerHTML={{__html:"try{document.documentElement.dataset.theme=localStorage.getItem('huiyan-theme')==='eye-care'?'eye-care':'light'}catch{};window.__huiyanBootstrap=window.__huiyanBootstrap||fetch('/huiyan/api/bootstrap',{credentials:'same-origin',cache:'no-store'}).then(function(r){return r.ok?r.json():null}).catch(function(){return null})"}}/></head><body><HubProvider><Shell>{children}</Shell></HubProvider></body></html>;
}
