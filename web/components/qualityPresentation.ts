// Repair whitespace around bold delimiters in generated prose, preserving code verbatim.
export function qualityMarkdown(text:string):string{
 return text.split(/(```[\s\S]*?```|~~~[\s\S]*?~~~|`[^`\n]*`)/g)
  .map((part,index)=>index%2?part:annotationText(part).replace(/\*\*([^\n*]+?)\*\*/g,(_,content:string)=>'**'+content.trim()+'**'))
  .join('');
}

export function annotationText(text:string):string{
 return text.replace(/【证据\s*\d+(?:\s*[,，、]\s*\d+)*\s*】/g,'');
}

// Match selections across hidden citations back to the unchanged original answer.
export function annotationSourceQuote(original:string,selection:string):string|null{
 if(!selection)return null;
 if(original.includes(selection))return selection;
 const spans=[...original.matchAll(/【证据\s*\d+(?:\s*[,，、]\s*\d+)*\s*】/g)];
 let visible='',cursor=0;const offsets:number[]=[];
 for(const span of spans){for(;cursor<span.index!;cursor++){visible+=original[cursor];offsets.push(cursor)}cursor=span.index!+span[0].length;}
 for(;cursor<original.length;cursor++){visible+=original[cursor];offsets.push(cursor)}
 const start=visible.indexOf(selection);
 return start<0?null:original.slice(offsets[start],offsets[start+selection.length-1]+1);
}
