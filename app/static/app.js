const $=id=>document.getElementById(id);let data=[],chosen=null,vector=null,raster=null,viewer=null,baseLayers={};
const map=L.map('map').setView([0,0],2);
baseLayers.street=L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'© OpenStreetMap'}).addTo(map);
baseLayers.satellite=L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',{maxZoom:19,attribution:'Tiles © Esri'});
baseLayers.terrain=L.tileLayer('https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png',{maxZoom:17,attribution:'© OpenTopoMap'});
function log(s){$('console').innerHTML=`<p>● ${s}</p>`+$('console').innerHTML}
function esc(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
async function req(url,opt){let r=await fetch(url,opt);if(!r.ok){let e=await r.json().catch(()=>({detail:r.statusText}));throw Error(e.detail||r.statusText)}return r}
async function refresh(){
 data=await(await req('/api/layers')).json();$('count').textContent=data.length;
 $('layers').innerHTML=data.map(x=>`<div class="layer ${x.id===chosen?'selected':''}" data-id="${x.id}"><span>${esc(x.name)}</span><span class="tag">${x.kind.toUpperCase()}</span></div>`).join('')||'No layers yet.';
 $('layer').innerHTML='<option value="">Choose layer</option>'+data.map(x=>`<option value="${x.id}" ${x.id===chosen?'selected':''}>${esc(x.name)}</option>`).join('');
 $('zoneRaster').innerHTML='<option value="">Choose raster</option>'+data.filter(x=>x.kind==='raster').map(x=>`<option value="${x.id}">${esc(x.name)}</option>`).join('');
 $('zoneVector').innerHTML='<option value="">Choose vector</option>'+data.filter(x=>x.kind==='vector').map(x=>`<option value="${x.id}">${esc(x.name)}</option>`).join('');
 document.querySelectorAll('.layer').forEach(e=>e.onclick=()=>select(e.dataset.id));
 let outs=await(await req('/api/outputs')).json();$('outputs').innerHTML=outs.map(x=>`<div class="out">${esc(x.name)} <a href="${x.url}">DOWNLOAD ↓</a></div>`).join('')||'Your results will appear here.';
}
async function select(id){
 chosen=id;$('layer').value=id;let x=data.find(a=>a.id===id);
 $('inspect').innerHTML=`<b>${esc(x.name)}</b><br>Type: ${x.kind} · CRS: ${esc(x.crs||'Unknown')}<br>Extent: ${x.bounds.map(v=>Number(v).toFixed(4)).join(', ')}<br>${x.kind==='raster'?`Dimensions: ${x.width} × ${x.height} · Bands: ${x.bands} · Pixel: ${x.dtype}`:`Features: ${x.features} · ${x.geometry_types.join(', ')}`}<br>Resolution: ${x.resolution?x.resolution.map(v=>Number(v).toFixed(3)).join(' × '):'Vector layer'}`;
 if(vector)map.removeLayer(vector);if(raster)map.removeLayer(raster);
 if(x.kind==='vector'){let gj=await(await req(`/api/layers/${id}/preview`)).json();vector=L.geoJSON(gj,{style:{color:'#5cdbd2',weight:2,fillColor:'#5cdbd2',fillOpacity:.16},pointToLayer:(f,ll)=>L.circleMarker(ll,{radius:5,color:'#5cdbd2'})}).addTo(map);if(vector.getBounds().isValid())map.fitBounds(vector.getBounds())}
 else{let r=await req(`/api/layers/${id}/preview`),u=URL.createObjectURL(await r.blob()),b=JSON.parse(r.headers.get('X-Raster-Bounds'));raster=L.imageOverlay(u,[[b[1],b[0]],[b[3],b[2]]],{opacity:.78}).addTo(map);map.fitBounds([[b[1],b[0]],[b[3],b[2]]])}
 await refresh();log(`Layer loaded: ${x.name}`);
}
async function upload(f){$('uploadMsg').textContent='Uploading '+f.name;let fd=new FormData();fd.append('file',f);try{let x=await(await req('/api/upload',{method:'POST',body:fd})).json();chosen=x.id;await refresh();await select(x.id);$('uploadMsg').textContent='Imported '+f.name}catch(e){$('uploadMsg').textContent=e.message}}
$('file').onchange=e=>e.target.files[0]&&upload(e.target.files[0]);$('drop').ondragover=e=>e.preventDefault();$('drop').ondrop=e=>{e.preventDefault();if(e.dataTransfer.files[0])upload(e.dataTransfer.files[0])};
function params(){
 let op=$('op').value, html={
 buffer:'<label>Buffer distance (metres)</label><input id="distance" type="number" value="100" min="0.01">',
 reproject:'<label>Target CRS</label><input id="crs" type="text" value="EPSG:4326">',
 dissolve:'<label>Group by field (optional)</label><input id="by" type="text" placeholder="county">',
 ndvi:'<label>Red band</label><input id="red" type="number" value="3" min="1"><label>NIR band</label><input id="nir" type="number" value="4" min="1"><p class="muted">Confirm the input raster band order before calculating.</p>',
 slope:'<label>Vertical z-factor</label><input id="z" type="number" value="1">',
 aspect:'<label>Vertical z-factor</label><input id="z" type="number" value="1">',
 hillshade:'<label>Sun azimuth</label><input id="az" type="number" value="315"><label>Sun altitude</label><input id="alt" type="number" value="45">',
 reclassify:'<label>Threshold value</label><input id="threshold" type="number" value="0.3" step="0.01"><p class="muted">Output: 1 where band 1 ≥ threshold, otherwise 0.</p>',
 clip_raster:'<label>Mask polygon layer</label><select id="mask">'+data.filter(x=>x.kind==='vector').map(x=>`<option value="${x.id}">${esc(x.name)}</option>`).join('')+'</select>',
 clip:'<label>Clip polygon layer</label><select id="mask">'+data.filter(x=>x.kind==='vector').map(x=>`<option value="${x.id}">${esc(x.name)}</option>`).join('')+'</select>',
 intersection:'',union:'',
 spatial_join:'<label>Join layer</label><select id="overlay">'+data.filter(x=>x.kind==='vector').map(x=>`<option value="${x.id}">${esc(x.name)}</option>`).join('')+'</select><label>Spatial predicate</label><select id="predicate"><option>intersects</option><option>within</option><option>contains</option><option>touches</option><option>crosses</option><option>overlaps</option></select>'
 };
 if(['intersection','union'].includes(op))html[op]=`<label>Overlay layer</label><select id="overlay">${data.filter(x=>x.kind==='vector').map(x=>`<option value="${x.id}">${esc(x.name)}</option>`).join('')}</select>`;
 $('params').innerHTML=html[op]||'';
}
$('op').onchange=params;params();
$('run').onclick=async()=>{
 if(!$('layer').value){$('jobMsg').textContent='Choose an input layer.';return}
 let op=$('op').value,b={operation:op};
 if($('distance'))b.distance=+$('distance').value;if($('crs'))b.crs=$('crs').value;if($('by'))b.by=$('by').value||null;
 if($('red')){b.red_band=+$('red').value;b.nir_band=+$('nir').value}if($('z'))b.z_factor=+$('z').value;
 if($('az')){b.azimuth=+$('az').value;b.altitude=+$('alt').value}
 if($('threshold'))b.threshold=+$('threshold').value;if($('mask'))b.mask_layer=$('mask').value;
 if($('overlay'))b.overlay_layer=$('overlay').value;if($('predicate'))b.predicate=$('predicate').value;
 $('run').disabled=true;$('jobMsg').textContent='Processing…';
 try{let o=await(await req('/api/analyze/'+$('layer').value,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)})).json();
  $('jobMsg').innerHTML='Complete. '+(o.outputs||[]).map(x=>`<a href="${x.url}" style="color:var(--accent)">${esc(x.format)} ↓</a>`).join(' · ');
  log(`${op} completed. ${o.outputs?.length||1} output file(s) created.`);await refresh();
 }catch(e){$('jobMsg').textContent=e.message;log('Analysis error: '+e.message)}finally{$('run').disabled=false}
};
$('zoneRun').onclick=async()=>{
 let r=$('zoneRaster').value,v=$('zoneVector').value;if(!r||!v){$('zoneMsg').textContent='Select both a raster and polygon layer.';return}
 $('zoneMsg').textContent='Calculating…';try{let o=await(await req(`/api/zonal-stats/${r}/${v}`,{method:'POST'})).json();$('zoneMsg').innerHTML=`Done: <a href="${o.download}" style="color:var(--accent)">${esc(o.output)} ↓</a> · ${o.rows} zones`;await refresh();log(`Zonal statistics exported for ${o.rows} zones`)}catch(e){$('zoneMsg').textContent=e.message}
};
$('statsBtn').onclick=async()=>{if(!chosen){log('Select a layer first.');return}try{let s=await(await req(`/api/layers/${chosen}/statistics`)).json();$('inspect').innerHTML+='<pre>'+esc(JSON.stringify(s,null,2))+'</pre>'}catch(e){log(e.message)}};
map.on('mousemove',e=>$('coords').textContent=`${e.latlng.lat.toFixed(5)}°, ${e.latlng.lng.toFixed(5)}°`);
function setBase(name){Object.entries(baseLayers).forEach(([k,l])=>{if(map.hasLayer(l))map.removeLayer(l);if(k===name)l.addTo(map)});document.querySelectorAll('.maptools button').forEach(b=>b.classList.toggle('active',b.dataset.base===name))}
$('baseStreet').dataset.base='street';$('baseSatellite').dataset.base='satellite';$('baseTerrain').dataset.base='terrain';
$('baseStreet').onclick=()=>setBase('street');$('baseSatellite').onclick=()=>setBase('satellite');$('baseTerrain').onclick=()=>setBase('terrain');
document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>{
 document.querySelectorAll('[data-view]').forEach(x=>x.classList.toggle('active',x===b));let three=b.dataset.view==='3d';
 $('map').classList.toggle('hide',three);$('globe').classList.toggle('hide',!three);
 if(three&&!viewer){viewer=new Cesium.Viewer('globe',{animation:false,timeline:false,geocoder:false,baseLayerPicker:true,sceneModePicker:false,terrainProvider:new Cesium.EllipsoidTerrainProvider()});
   viewer.scene.globe.enableLighting=true; if(vector){/* vector features are available in the 2D canvas; use Cesium GeoJSON upload in next iteration */}}
 setTimeout(()=>three?viewer?.resize():map.invalidateSize(),120);
});
refresh().catch(e=>log(e.message));
