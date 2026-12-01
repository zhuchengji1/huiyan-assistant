export type ReaderKind = 'pdf' | 'slides' | 'article';
export type Box = [number, number, number, number];
export type ReaderSource = {
  document_id:string; title:string; version:number; kind?:ReaderKind; page?:number|null;
  block?:string|null; rect?:Box|null; boxes?:Box[]; quote?:string; color?:string;
};
export type ReaderNote = {
  id:string; title:string; document_id?:string; page?:number; version?:number;
  note:string; content:string; type:string; state:string; tags:string[]; sources:ReaderSource[];
};
export type WordBlock = {
  id:string; kind:'heading'|'paragraph'|'table'; level?:number; text:string; page?:number; rows?:string[][]; images?:string[];
};
export type ReaderStructure = {
  kind:ReaderKind; ratios?:number[]; outline?:{page:number;title:string;level?:number}[]; blocks?:WordBlock[];
  location?:{block?:string;ratio:number}; vision?:boolean;
};
export type NoteReview={action:'check'|'expand';text:string};

export type ReaderContext = {
  reading_related?: boolean;
  reading_scope:string; reading_block?:string; reading_end?:number; reading_rect?:Box;
  reading_documents?:string[]; reading_note_review?:NoteReview;
};

export function sourceHref(source: Pick<ReaderSource,'document_id'|'page'|'block'|'rect'>) {
  const query=new URLSearchParams({document:source.document_id});
  if(source.page)query.set('page',String(source.page));
  if(source.block)query.set('block',source.block);
  if(source.rect)query.set('region',source.rect.join(','));
  return '/reading?'+query;
}

export function practiceReviewHref(documentId:string,page:number,showMarks=false){
  const query=new URLSearchParams({document:documentId,page:String(page),review:'1'});
  if(showMarks)query.set('marks','1');
  return '/reading?'+query;
}

export type TutoringThread={submission:string;question:string};

export function tutoringSourceHref(source:Pick<ReaderSource,'document_id'|'page'|'block'>,thread:TutoringThread){
  const query=new URLSearchParams({review:'1',ts:thread.submission,tq:thread.question});
  return sourceHref(source)+'&'+query;
}

export function paperReadingHref(file:string,year?:number){
  const query=new URLSearchParams({paper:file});
  if(year)query.set('year',String(year));
  return '/reading?'+query;
}

export function matchesReadingSearch(query:string,...fields:string[]){
  const text=fields.join(' ').normalize('NFKC').toLocaleLowerCase();
  return query.normalize('NFKC').toLocaleLowerCase().trim().split(/\s+/).every(word=>text.includes(word));
}

export function sourceLocation(source:ReaderSource) {
  if(source.block)return '段落';
  return source.kind==='slides'?'第 '+source.page+' 张':'第 '+source.page+' 页';
}

