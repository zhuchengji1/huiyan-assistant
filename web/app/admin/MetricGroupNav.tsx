import {METRIC_GROUPS,metricGroup,type MetricGroup} from './metricGroups';

export default function MetricGroupNav({value,onChange,metrics}:{value:MetricGroup;onChange:(value:MetricGroup)=>void;metrics:Record<string,unknown>}){
 return <div className="metric-group-nav" role="group" aria-label="指标分类">{METRIC_GROUPS.map(group=><button type="button" key={group.id} className={value===group.id?'selected':''} aria-pressed={value===group.id} onClick={()=>onChange(group.id)}><span><strong>{group.title}</strong><small>{Object.keys(metrics).filter(key=>metricGroup(key)===group.id).length} 项指标</small></span><em>{group.question}</em></button>)}</div>;
}
