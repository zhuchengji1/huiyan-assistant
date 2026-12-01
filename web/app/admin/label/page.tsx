import {redirect} from 'next/navigation';
export default function LegacyLabel({searchParams}:{searchParams:{run?:string;case?:string}}){
 const query=new URLSearchParams();if(searchParams.run)query.set('run',searchParams.run);if(searchParams.case)query.set('case',searchParams.case);
 redirect('/admin/quality/standards'+(query.size?'?'+query.toString():''));
}
