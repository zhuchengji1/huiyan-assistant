'use client';
import Link from 'next/link';
import {useState} from 'react';
import HomeAssistant,{HomeNews,homeNewsKey} from '../components/HomeAssistant';
import VideoFeed from '../components/VideoFeed';
import HomeLearning from '../components/HomeLearning';
export default function Home(){
 const [items,setItems]=useState<HomeNews[]>([]),[selected,setSelected]=useState(''),[open,setOpen]=useState(false);
 return <div className="home">
 <HomeAssistant items={items} selected={selected} setSelected={setSelected} open={open} setOpen={setOpen}/>
 <div className="dashboard-grid home-two-column"><HomeLearning/><VideoFeed onNewsChange={setItems}
  onExplain={item=>{setSelected(homeNewsKey(item));setOpen(true);}}/></div><footer className="home-footer"><span>慧研 · 让每一次学习有所依据</span><Link href="/admin">本机管理后台</Link></footer></div>;}
