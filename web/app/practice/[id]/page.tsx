import {redirect} from 'next/navigation';
export default function Legacy({params}:{params:{id:string}}){redirect('/practice?document='+encodeURIComponent(params.id));}
