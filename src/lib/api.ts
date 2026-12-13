export const API=process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000';
export async function req<T>(path:string,body?:unknown):Promise<T>{
 const res=await fetch(API+path,body===undefined?{cache:'no-store'}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
 if(!res.ok){const data=await res.json().catch(()=>({detail:res.statusText}));throw new Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail));}return res.json();
}
export type Point={lat:number;lng:number};
export type City=Point & {id:string;label:string;roads:GeoJSON.FeatureCollection};
export type Camera=Point & {id:string;name:string;tier:string;organization:string;clock_drift_uncertainty_min:number;stream_status:string;access_policy:string;mock_feed_path:string};
export type POI=Point & {id:string;label:string;place_type:string;sheltered:boolean};
export type Box={x:number;y:number;w:number;h:number};
export type Frame={id:string;lighting_regime:string;frame_path:string;url:string;sha256:string;bbox:Box};
export type Case={id:string;title:string;child_age_bracket:string;status:string;city_id:string;created_at:string};
export type Sighting=Point & {id:string;status:string;spatial_uncertainty_m:number;timestamp_est:string|null;time_uncertainty_min:number;lighting_regime:string;frame_path:string;bbox_json:Box|null;confidence_score:number;attributes_json:Record<string,unknown>};
export type Familiar=Point & {id:string;label:string;place_type:string;weight:number};
export type Detail=Case & {sightings:Sighting[];familiar_places:Familiar[]};
export type Event={id:string;seq_num:number;event_type:string;summary:string;timestamp:string;event_hash:string;prev_hash:string;metadata_json:Record<string,unknown>};
export type Verification={valid:boolean;checked:number;head_hash:string;first_invalid_seq:number|null;frame_checks:{seq_num:number;valid:boolean}[]};
export const tiers=[{id:'TIER_1_PUBLIC',label:'Public',color:'#47d8cf',icon:'●'},{id:'TIER_2_COMMERCIAL',label:'Commercial',color:'#f3bb56',icon:'■'},{id:'TIER_3_PRIVATE',label:'Restricted',color:'#a3b2c3',icon:'▣'}];
export type SearchResult={node_count:number;run_id?:string;sighting_id?:string;rain_used?:boolean;night_used?:boolean;motion?:{status:string;reason:string;speed_mps:number|null;speed_interval_mps:number[]|null;heading_deg:number|null;transit_branches:{from:string;to:string;lat:number;lng:number}[]};pruning?:{camera_id:string;affected_nodes:number;window_overlap:number}[];graph_source:string;profile:{age:string;speed_mps:number;dispersion_factor:number;calibration:string};elapsed_min:number;elapsed_scenarios_min:number[];weather:{source:string;rain_mm:number|null;temperature_c:number|null;night:boolean|null;sunrise:string|null;sunset:string|null;warning?:string};shelter_mixture:number;rings:GeoJSON.FeatureCollection<GeoJSON.Polygon|GeoJSON.MultiPolygon>;quantiles:{quantile:number;mass:number;nodes:number;max_network_distance_m:number}[];priorities:{id:string;name:string;tier:string;expected_information_gain_bits:number;modeled_coverage_mass:number;clock_uncertainty_min:number;action:string}[];warnings:string[]};
