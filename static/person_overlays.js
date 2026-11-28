// People on screen: a photo appears over the playing picture when the narration names
// someone. Timing comes from the SRT; the same image is used by the monitor and the export.

function personOverlayData(){return P?.person_overlays||{windows:[],people:[],notes:[],settings:{},moments:{}}}
function personMs(ms){const s=Math.max(0,ms/1000),m=Math.floor(s/60);return `${m}:${String(Math.floor(s-m*60)).padStart(2,'0')}`}
// Build long SRT-match lists only when their person is expanded; never build
// thousands of checkbox nodes on initial Setup paint or after a photo upload.
const personMomentData=new Map();
function mountPersonMoments(details,id){
 if(!details.open)return;
 const list=details.querySelector('ul');if(!list||list.dataset.ready)return;
 const item=personMomentData.get(id);if(!item)return;
 const {person,mentions}=item;
 const highlight=(text,said)=>{const i=String(text).toLowerCase().indexOf(String(said).toLowerCase());return i<0?E(text):E(text.slice(0,i))+'<mark>'+E(text.slice(i,i+said.length))+'</mark>'+E(text.slice(i+said.length))};
 list.innerHTML=mentions.map(m=>{
  const off=m.blocked==='turned off for this line',other=m.blocked&&!off;
  return `<li class="${m.blocked?'person-moment-off':''}">
   <label class="check"><input type="checkbox" ${m.blocked?'':'checked'} ${other?'disabled':''} onchange="togglePersonLine('${person.id}',${m.cue},this.checked)"></label>
   <span class="small">line ${m.cue} · ${personMs(m.ms)}</span> “${highlight(m.text,m.said)}”
   ${m.blocked?'':m.footage?'<span class="person-flag warn">scripted footage has priority — photo not shown</span>':'<span class="person-flag">photo candidate</span>'}
   ${m.via?`<span class="person-flag">about ${E(m.via)}'s ${E(person.role||'relative').toLowerCase()}</span>`:''}
   ${m.short&&!m.blocked?'<span class="person-flag warn">first name or surname only: check it is them</span>':''}
   ${other?`<span class="person-flag">${E(m.blocked)}</span>`:''}</li>`}).join('');
 list.dataset.ready='1';
}
const PERSON_ROLES=['Survivor','Family member','Relative','Victim','Suspect','Mother','Father','Brother','Sister','Grandmother','Grandfather','Boyfriend','Girlfriend','Wife','Husband','Son','Daughter','Aunt','Uncle','Cousin','Witness','Detective','Lawyer'];

// People on screen. A person's photo is shown whenever the narration says their name.
// Add people here (or with P-rows in the footage sheet). Every line that names them is
// listed under them, so the right person can be checked line by line before export.
function peopleCardHTML(){
 if(P?.edit_mode!=='documentary')return '';
 personMomentData.clear();
 const data=personOverlayData(),conf=data.settings||{},allPeople=P.people||[],moments=data.moments||{};
 const featuredIds=new Set((data.people||[]).map(p=>p.id));
 const people=allPeople.filter(p=>featuredIds.has(p.id));
 const supporting=allPeople.filter(p=>!featuredIds.has(p.id));
 const info=Object.fromEntries((data.people||[]).map(x=>[x.id,x]));
 const opt=(value,label,current)=>`<option value="${value}"${value===current?' selected':''}>${label}</option>`;
 const mark=(text,said)=>{const i=text.toLowerCase().indexOf(String(said).toLowerCase());return i<0?E(text):E(text.slice(0,i))+'<mark>'+E(text.slice(i,i+said.length))+'</mark>'+E(text.slice(i+said.length))};
 const rows=people.map(person=>{
  const i=info[person.id]||{},gallery=(Array.isArray(person.photos)&&person.photos.length?person.photos:[person.photo].filter(Boolean)).slice(0,5),photo=!!(gallery.length&&i.has_photo),list=moments[person.id]||[];
  const shown=Number(i.windows||0),check=list.filter(m=>m.short&&!m.blocked).length;
  const same=(i.same_photo_as||[]);
  const status=!photo?'<span class="person-status warn">No photo</span>':(conf.enabled!==true||person.show!==true)?'<span class="person-status">Off · approval needed</span>':shown?`<span class="person-status ready">${shown} photo placement${shown===1?'':'s'} planned</span>`:'<span class="person-status warn">0 photo placements · check video priority</span>';
  const sameNote=photo&&same.length?`<p class="person-flag warn">Same photo as ${E(same.join(', '))}: this is a group picture, not ${E(person.name)}'s own. Replace it with their own photo, or untick Show photo.</p>`:'';
  personMomentData.set(person.id,{person,mentions:list});
  const thumbnails=gallery.map((pic,index)=>`<div class="person-gallery-entry">
   <img loading="lazy" src="/api/projects/${P.id}/people/${person.id}/photo?index=${index}&v=${encodeURIComponent(pic.uploaded||'')}" alt="${E(person.name)} photo ${index+1}">
   <span>${index+1} / ${gallery.length}</span>
   <button type="button" title="Cut away news panels, logos or black bars" onclick="openPhotoCrop({person:'${person.id}',index:${index}})">Adjust crop</button>
   <button type="button" title="Remove this photo only" onclick="removePersonPhoto('${person.id}',${index})">Remove</button>
  </div>`).join('');
  return `<div class="person-row" data-person-id="${person.id}">
   <div class="person-thumb">${photo?`<img loading="lazy" src="/api/projects/${P.id}/people/${person.id}/photo?index=0&v=${encodeURIComponent(gallery[0].uploaded||'')}" alt="">`:'<span>No photo</span>'}</div>
   <form class="person-form" onsubmit="savePerson(event,'${person.id}')">
    <div class="person-head"><strong>${E(person.name)}</strong>${person.role?` <span class="small">${E(person.role)}</span>`:''} ${status}<label class="check person-quick-toggle"><input type="checkbox" ${person.show===true?'checked':''} onchange="quickPersonToggle('${person.id}',this.checked)"> Show</label></div>
    ${sameNote}
    <div class="person-gallery-bar">
     <strong>${gallery.length} of 5 photos</strong>
     <label class="file-button ${gallery.length>=5?'is-disabled':''}">＋ Add photo
       <input type="file" accept="image/*,.heic,.heif,.avif" ${gallery.length>=5?'disabled':''} onchange="addPersonPhoto(this,'${person.id}')">
     </label>
     <label class="file-button">${photo?'Replace first photo':'Upload first photo'}
       <input type="file" name="photo" accept="image/*,.heic,.heif,.avif" onchange="savePersonForm(this.form,'${person.id}')">
     </label>
     ${gallery.length>1?'<span class="small">Auto rotate · no immediate repeat until all photos are used</span>':''}
    </div>
    ${gallery.length?`<details class="person-gallery-details"><summary>View / remove ${gallery.length} photos</summary><div class="person-gallery-strip">${thumbnails}</div></details>`:''}
    <details class="person-detail-options"><summary>Change primary photo, name or matching rules</summary>
   <div class="person-fields">
     <label>Name<input name="name" value="${E(person.name)}" required></label>
     <label>Role<input name="role" list="person-roles" value="${E(person.role||'')}" placeholder="Victim, Suspect, Mother…"></label>
     <label class="wide">Approved complete-name aliases <span class="small">(comma separated; enter only verified spellings)</span><input name="aliases" value="${E((person.aliases||[]).join(', '))}"></label>
     ${(person.suggested_aliases||[]).length?`<p class="small wide">SRT spelling suggestions (review before copying into aliases): ${E((person.suggested_aliases||[]).join(', '))}</p>`:''}
     <label class="wide">Not this person <span class="small">(phrases to ignore, e.g. Harris County)</span><input name="exclude" value="${E((person.exclude||[]).join(', '))}"></label>
    </div>
    <div class="inline">
     <label class="check"><input type="checkbox" name="show" ${person.show===true?'checked':''} onchange="savePersonForm(this.form,'${person.id}')"> Show photo</label>
     <label>Photo frequency<select name="photo_frequency" onchange="savePersonForm(this.form,'${person.id}')">${[0,25,50,75,100].map(v=>opt(v,v+'%',person.photo_frequency??100)).join('')}</select></label>
     <label class="check" title="Optional override for this person; core-case people get narration priority automatically when Automatic is on."><input type="checkbox" name="photo_over_video" ${person.photo_over_video===true?'checked':''} onchange="savePersonForm(this.form,'${person.id}')"> Always prefer this approved photo in narration (optional)</label>
     <label class="check"><input type="checkbox" name="short_names" ${(person.short_names===true)?'checked':''} onchange="savePersonForm(this.form,'${person.id}')"> Allow short-name/one-word aliases (manual opt-in)</label>
     <button type="submit">Save</button>
     <button type="button" onclick="findPersonSpellings('${person.id}')">Find SRT spellings</button>
     ${photo?`<button type="button" onclick="previewPersonCard('${person.id}')">Preview portrait</button>`:''}
     <button type="button" onclick="removePerson('${person.id}')">Remove</button>
    </div>
   </details>
    ${list.length?`<details class="person-moments" ontoggle="mountPersonMoments(this,'${person.id}')"><summary>${list.length} line${list.length===1?'':'s'} name ${E(person.name)}${check?` · <span class="warn">${check} to check</span>`:''} — untick a line to keep the photo off it</summary><ul></ul></details>`:'<p class="small">The narration never names them yet. Check the spelling against your SRT.</p>'}
   </form></div>`}).join('');
 const notes=(data.notes||[]).map(n=>`<li>${E(n)}</li>`).join('');
 // Every planned photo: who, which subtitle lines, and the film-master IN/OUT.
 const report=(data.window_report||[]);
 const windowList=report.length?`<details class="photo-window-list"><summary>${report.length} photo window${report.length===1?'':'s'} on the film — person, lines, IN → OUT</summary><table class="photo-window-table"><thead><tr><th>Person</th><th>Lines</th><th>IN</th><th>OUT</th><th>Name</th></tr></thead><tbody>${report.map(r=>`<tr><td>${E(r.name)}</td><td>${E(r.cues.length>1?r.cues[0]+'–'+r.cues.at(-1):String(r.cues[0]))}</td><td>${E(r.in)}</td><td>${E(r.out)}</td><td>${r.name_shown?'shown':''}</td></tr>`).join('')}</tbody></table></details>`:'';
 const total=(data.windows||[]).length;
 return `<section class="card setup-card setup-footage people-card"><div class="setup-card-heading"><span class="setup-step">07</span><h3>Featured case people · photographs</h3><span class="setup-status ${total?'ready':''}">${total} photo${total===1?'':'s'} on screen</span></div>
  <p>Upload or select a case photo, assign its verified subject and role, and switch on automatic photo storytelling once. Victims and suspects receive priority; long interviews and protected minors remain protected. No changes to picture/audio source timing.</p>
  <p class="small">Portraits are OFF by default for source-only documentaries. Enable both the project overlay and an individual verified person before any automatic photo appears. Cinematic person introductions show only the verified name at the first approved photo appearance; no role or allegation is added. You confirm who is in each photo and that you may use it. The editor does not check identity, source or publication rights.</p>
  <div class="smart-photo-director">
   <label class="check"><input type="checkbox" ${conf.smart_photo_mode===true?'checked':''}
     onchange="toggleSmartPhotoStory(this.checked)">
     <strong>Automatic photo storytelling</strong> · recommended</label>
   <p class="small">Every still visual gets restrained professional movement: uploaded photographs, approved P## photo-carrier clips, and verified static-image intervals inside source clips. Moves vary without resetting at subtitle boundaries. Approved photos appear in narration only; never across genuine interview audio. Source media and interview audio remain unchanged.</p>
  </div>
  ${personAssetPickerHTML()}
  <details class="smart-photo-advanced"><summary>Still & photo motion director</summary>
  <div class="inline person-settings">
   <label class="check"><input type="checkbox" ${conf.enabled===true?'checked':''} onchange="savePersonSettings({enabled:this.checked})"> Show photos in preview and export</label>
   <label>Show photo<select onchange="savePersonSettings({style:this.value})">${opt('full','Full screen',conf.style)}${opt('card','Corner card',conf.style)}</select></label>
   <label>For<select onchange="savePersonSettings({timing:this.value})">${opt('cue','The whole SRT line',conf.timing)}${opt('first_half','First half of SRT line',conf.timing)}${opt('second_half','Second half of SRT line',conf.timing)}${opt('fixed','A fixed time',conf.timing)}</select></label>
   ${conf.timing==='fixed'?`<label>Stays up<select onchange="savePersonSettings({hold_ms:Number(this.value)})">${[2500,3500,5000,7000].map(v=>opt(v,(v/1000)+' s',conf.hold_ms)).join('')}</select></label>`:''}
   <label>Placement<select onchange="savePersonSettings({placement_mode:this.value})">${opt('contextual','Intelligent contextual',conf.placement_mode||'contextual')}${opt('intro','Introduction only',conf.placement_mode)}${opt('legacy','Legacy name matching',conf.placement_mode)}</select></label>
   <label>Motion style<select onchange="savePersonSettings({photo_style:this.value})">${opt('moves','Contextual cinematic reveals',conf.photo_style||'moves')}${opt('cut','Clean cut',conf.photo_style)}${opt('dissolve','Short dissolve',conf.photo_style)}</select></label>
   <p class="small">Names show at each person's <strong>first introduction only</strong>. Photos are always centred, with news panels and logos cut away.</p>
   <label class="check"><input type="checkbox" ${conf.pair_photos!==false?'checked':''} onchange="savePersonSettings({pair_photos:this.checked})"> Two people named in one line: show them side by side</label>
   ${(conf.photo_style||'moves')==='moves'?`<label>Motion direction<select onchange="savePersonSettings({photo_motion:this.value})">${opt('auto_story','Automatic edited variety (recommended)',conf.photo_motion||'auto_story')}${opt('portrait_reveal','Portrait reveal · close, wide, emphasis',conf.photo_motion)}${opt('push_left','Diagonal push left, then hold',conf.photo_motion)}${opt('push_right','Diagonal push right, then hold',conf.photo_motion)}${opt('reveal_left','Reveal left, then hold',conf.photo_motion)}${opt('reveal_right','Reveal right, then hold',conf.photo_motion)}${opt('zoom_in','Clean push in, then hold',conf.photo_motion)}${opt('zoom_out','Clean pull back, then hold',conf.photo_motion)}${opt('drift_up_right','Short diagonal rise, then hold',conf.photo_motion)}${opt('drift_down_left','Short diagonal drop, then hold',conf.photo_motion)}</select></label>
   <label>Motion energy<select onchange="savePersonSettings({photo_motion_intensity:this.value})">${opt('subtle','Controlled · settles in about 3 seconds',conf.photo_motion_intensity||'medium')}${opt('medium','Standard · settles in about 2.25 seconds (recommended)',conf.photo_motion_intensity||'medium')}${opt('strong','Bold · settles in about 1.6 seconds',conf.photo_motion_intensity)}</select></label>
   <p class="small">These two controls apply immediately to featured-photo overlays, uploaded stills, P## photo-carrier clips and verified static-image intervals. The move finishes, then holds a composed frame—no endless slow dragging.</p>`:''}
   <label class="check"><input type="checkbox" ${conf.cinematic_name_intro!==false?'checked':''} onchange="savePersonSettings({cinematic_name_intro:this.checked})"> Cinematic name introduction (first appearance only)</label>
   ${P.visual_plan_applied?`<label class="check"><input type="checkbox" ${conf.with_visual_plan?'checked':''} onchange="savePersonSettings({with_visual_plan:this.checked})"> Also show name cards with the visual plan</label>`:''}
  </div>
  </details>
  ${animatedNameLabelsHTML(data)}
  ${windowList}
  ${notes?`<details><summary>Notes (${(data.notes||[]).length}) — skipped or delayed mentions</summary><ul class="issues">${notes}</ul></details>`:''}
  ${rows||'<p class="muted">No featured portrait subjects yet. Video speakers remain available in Footage.</p>'}
  ${supporting.length?`<details><summary>Supporting people · clips only (${supporting.length})</summary><p class="small">These people remain available through their authentic video clips; they do not receive automatic portrait overlays. Existing photos have not been deleted.</p><p class="small">${supporting.map(p=>E(p.name)).join(' · ')}</p></details>`:''}
  <datalist id="person-roles">${PERSON_ROLES.map(r=>`<option value="${r}">`).join('')}</datalist>
  <form class="person-row person-add" onsubmit="addPerson(event)">
   <div class="person-fields">
    <label>Name as the narration says it<input name="name" required placeholder="Full name"></label>
    <label>Role<input name="role" list="person-roles" placeholder="Victim, Suspect, Mother…"></label>
    <label class="wide">Photo <span class="small">(any photo file)</span><input type="file" name="photo" accept="image/*,.heic,.heif,.avif"></label>
   </div>
   <div class="inline"><button class="new" type="submit">＋ Add person</button></div>
  </form>
 </section>`;
}

let featuredAssetPick='';
function personAssetPickerHTML(){
 const photos=(P.assets||[]).filter(a=>a.kind==='image'&&!a.derived_from);
 if(!photos.length)return `<p class="small">No imported photos yet. Upload photos in Case footage & photos above, then assign them here.</p>`;
 const known=(P.people||[]).filter(p=>p.id);
 return `<form id="person-media-assign" class="person-media-assign" onsubmit="assignProjectPhoto(event)">
  <strong>Use a photo already in your project</strong>
  <div class="person-media-controls">
   <label>Photo<select name="asset_id" required>${photos.map(a=>`<option value="${E(a.id)}" ${featuredAssetPick===a.id?'selected':''}>${E(a.original_name||a.name)}</option>`).join('')}</select></label>
   <label>Person<select name="person_id" onchange="personAssignMode(this.form)"><option value="">＋ New person</option>${known.map(p=>`<option value="${E(p.id)}">${E(p.name)} · ${E(p.role||'Unclassified')}</option>`).join('')}</select></label>
   <label class="person-new-field">Full verified name<input name="name" placeholder="Full name from narration"></label>
   <label class="person-new-field">Role<select name="role"><option value="Victim">Victim</option><option value="Suspect">Suspect</option><option value="Mother">Mother</option><option value="Father">Father</option><option value="Grandmother">Grandmother</option><option value="Family member">Family member</option><option value="Witness">Witness</option><option value="Other">Other (no automatic photo)</option></select></label>
  </div>
  <label class="check"><input type="checkbox" name="identity_confirmed" required> I verified the person shown and have reviewed whether this photo may be used.</label>
  <button class="new" type="submit">Assign photo to person</button>
  <p class="small">Photos stay in the media library too. Assigning a picture does not automatically establish identity, rights, or permission to publish. Never assign protected children automatically.</p>
 </form>`;
}
function personAssignMode(form){
 const existing=!!form.elements.person_id.value;
 form.querySelectorAll('.person-new-field').forEach(el=>el.hidden=existing);
}
function openFeaturedPhotoPicker(assetId){
 featuredAssetPick=assetId;
 changeTab('brief');
 const root=document.querySelector('#person-media-assign');
 if(!root){toast('Open Setup to assign a photo.');return}
 root.elements.asset_id.value=assetId;
 root.scrollIntoView({block:'center',behavior:'smooth'});
 root.classList.add('photo-assign-highlight');setTimeout(()=>root.classList.remove('photo-assign-highlight'),1700);
}
async function assignProjectPhoto(event){
 event.preventDefault();const form=event.currentTarget;
 featuredAssetPick=form.elements.asset_id.value;
 const id=form.elements.person_id.value,person=(P.people||[]).find(p=>p.id===id);
 const name=person?person.name:form.elements.name.value.trim();
 if(!name){toast('Enter a verified person name.');return}
 if(!form.elements.identity_confirmed.checked){toast('Confirm the photo’s identity and publication review.');return}
 const fd=new FormData();
 if(id)fd.set('id',id);
 fd.set('name',name);fd.set('asset_id',form.elements.asset_id.value);
 fd.set('identity_confirmed','1');
 if(!person)fd.set('role',form.elements.role.value);
 fd.set('show','1');
 if(person)fd.set('photo_action','add');
 if(person){fd.set('short_names',person.short_names?'1':'0');fd.set('photo_over_video',person.photo_over_video?'1':'0')}
 if(await personRequest(`/api/projects/${P.id}/people`,'POST',fd))toast('Photo assigned. Automatic narration placements are ready for review.');
}

function updatePeopleCardOnly(){
 // Updating a portrait or checkbox must not rebuild the timeline or repaint the
 // entire Setup dialog. Preserve open details and current scroll position.
 const old=document.querySelector('#manage-dialog .people-card');
 if(!old){return}
 const expanded=[...old.querySelectorAll('details[open]')].map(d=>({person:d.closest('[data-person-id]')?.dataset.personId||'',cls:d.className}));
 const target=document.querySelector('#content');const scroll=target?.scrollTop||0;
 const holder=document.createElement('div');holder.innerHTML=peopleCardHTML();
 const fresh=holder.firstElementChild;
 if(!fresh)return;
 old.replaceWith(fresh);
 for(const it of expanded){
  const scope=it.person?fresh.querySelector(`[data-person-id="${it.person}"]`):fresh;
  const detail=scope&&[...scope.querySelectorAll('details')].find(x=>x.className===it.cls);
  if(detail)detail.open=true;
 }
 if(target)target.scrollTop=scroll;
}
async function personRequest(url,method,body){
 try{
  const next=await api(url,method,body);
  if(!P||P.id!==next.id)return false;
  P=next;
  if(document.querySelector('#manage-dialog .people-card'))updatePeopleCardOnly();
  else if(typeof renderManagement==='function')renderManagement();
  if(typeof requestEditorTick==='function')requestEditorTick();
  return true;
 }catch(e){toast(e.message);return false}
}
async function addPersonPhoto(input,id){
 const file=input?.files?.[0];if(!file)return;
 const person=(P?.people||[]).find(p=>p.id===id);if(!person)return;
 const fd=new FormData();fd.set('id',id);fd.set('name',person.name);
 fd.set('photo_action','add');fd.set('photo',file);
 input.disabled=true;
 const ok=await personRequest(`/api/projects/${P.id}/people`,'POST',fd);
 if(ok)toast('Photo added. Storyroom rotates approved photos across planned appearances.');
 else input.disabled=false;
}
async function removePersonPhoto(id,index){
 if(!confirm('Remove this one photo from the person’s photo set?'))return;
 const ok=await personRequest(`/api/projects/${P.id}/people/${id}/photos/${index}`,'DELETE');
 if(ok)toast('Photo removed; remaining photos automatically rotate.');
}
function personFormData(form,id){
 const f=new FormData();if(id)f.append('id',id);
 for(const key of ['name','role','aliases','exclude','photo_frequency']){const el=form.elements[key];if(el)f.append(key,el.value)}
 for(const key of ['show','short_names','photo_over_video']){const el=form.elements[key];if(el)f.append(key,el.checked?'1':'0')}
 const file=form.elements.photo?.files?.[0];if(file)f.append('photo',file);
 return f;
}
async function quickPersonToggle(id,on){
 const person=(P.people||[]).find(p=>p.id===id);if(!person)return;
 const fd=new FormData();fd.set('id',id);fd.set('name',person.name);fd.set('show',on?'1':'0');
 await personRequest(`/api/projects/${P.id}/people`,'POST',fd);
}
async function savePerson(event,id){event.preventDefault();if(await personRequest(`/api/projects/${P.id}/people`,'POST',personFormData(event.target,id)))toast('Saved.')}
function savePersonForm(form,id){return personRequest(`/api/projects/${P.id}/people`,'POST',personFormData(form,id))}
async function addPerson(event){event.preventDefault();const form=event.target;if(!form.elements.photo.files.length&&!confirm('Add this person without a photo? Nothing can show until you upload one.'))return;if(await personRequest(`/api/projects/${P.id}/people`,'POST',personFormData(form,'')))toast('Added. Their lines are listed under them.')}
async function removePerson(id){const person=(P.people||[]).find(x=>x.id===id);if(!confirm(`Remove ${person?.name||'this person'} and their photo from this production?`))return;await personRequest(`/api/projects/${P.id}/people/${id}`,'DELETE')}
async function toggleSmartPhotoStory(on){
 const alreadyEnabled=P?.person_overlays?.settings?.enabled===true;
 const ok=await personRequest(`/api/projects/${P.id}`,'PATCH',
   {person_overlay_settings:{smart_photo_mode:on,enabled:on||alreadyEnabled,style:'full',photo_style:'moves',photo_motion:'auto_story',photo_motion_intensity:'medium'}});
 if(!ok||!on)return;
 if(!P?.scenes?.length){toast('Automatic photo storytelling enabled. New Beat builds will animate uploaded photos, photo-carrier clips and verified static clip intervals.');return}
 try{
  // One click applies the existing cinematic transition engine as well as
  // photo movement. Manually chosen/locked cuts are preserved by the API.
  const result=await api(`/api/projects/${P.id}/documentary-transitions`,'POST',
    {action:'auto',style:'cinematic',duration:'standard'});
  P=result.project;
  if(typeof renderProject==='function')renderProject();
  toast('Photo motion applied to uploaded images and still imagery carried inside clips. Existing manual cuts are preserved.');
 }catch(e){toast('Photo motion enabled, but automatic cuts were not applied: '+e.message)}
}
function savePersonSettings(change){return personRequest(`/api/projects/${P.id}`,'PATCH',{person_overlay_settings:change})}
function previewPersonCard(id){window.open(`/api/projects/${P.id}/people/${id}/card.png?v=${Date.now()}`,'_blank')}
function togglePersonLine(id,cue,on){
 const person=(P.people||[]).find(x=>x.id===id);if(!person)return;
 const skip=new Set((person.skip_cues||[]).map(Number));if(on)skip.delete(cue);else skip.add(cue);
 const f=new FormData();f.append('id',id);f.append('name',person.name);f.append('skip_cues',[...skip].join(','));
 return personRequest(`/api/projects/${P.id}/people`,'POST',f);
}
function findPersonSpellings(id){
 const person=(P.people||[]).find(x=>x.id===id);if(!person)return;
 const f=new FormData();f.append('id',id);f.append('name',person.name);f.append('find_spellings','1');
 return personRequest(`/api/projects/${P.id}/people`,'POST',f).then(ok=>ok&&toast('SRT spelling suggestions found. Review and approve aliases manually.'));
}

function personOverlayAt(t){
 const data=personOverlayData();if(data.settings?.enabled===false)return null;
 const windows=data.windows||[],ms=t*1000;
 // Planning windows are on the film clock and ordered by start. A binary lookup
 // avoids rescanning hundreds of appearances at every animation frame.
 let low=0,high=windows.length;
 while(low<high){const mid=(low+high)>>1;
  if(windows[mid].start_ms<=ms)low=mid+1;else high=mid;
 }
 const active=windows[low-1];
 return active&&ms<active.end_ms?active:null;
}
function updatePersonOverlay(t){
 const frame=$('#monitor-frame');if(!frame)return;
 updateAnimatedNameLabelOverlay(t,frame);
 let node=$('#person-overlay');
 if(!node){node=document.createElement('img');node.id='person-overlay';node.alt='';node.className='person-overlay';
  const captions=$('#editor-captions');frame.insertBefore(node,captions||null)}
 const pData=personOverlayData();
 const nlActive=pData.name_label_settings?.enabled!==false;
 const w=(window.docTimelineData?.status==='ready')?personOverlayAt(t):null,g=pData.geometry;
 const motion=w?.motion||{};
 const fadeFor=w&&pData.settings?.smart_photo_mode?Math.min(220,(w.end_ms-w.start_ms)/3):0;
 const op=w?personPhotoOpacity(w,t,fadeFor):1;
 const cam=w&&window.Cinematic?(w.camera!==undefined?w.camera:(pData.cameras||{})[w.person_id]):null;
 const showLegacyIntro=!!(w?.name_intro&&!nlActive);
 const showLegacyPartnerIntro=!!(w?.partner_name_intro&&!nlActive);
 const layered=!!(w&&(cam||showLegacyIntro||w.partner_id||showLegacyPartnerIntro));
 personMotionOverlay(frame,w,g,cam,t,op,nlActive);
 if(!w||!g||layered){if(node.classList.contains('on'))node.classList.remove('on');return}
 const src=`/api/projects/${P.id}/people/${w.person_id}/card.png?index=${w.photo_index||0}&intro=${showLegacyIntro?1:0}&v=${encodeURIComponent(pData.updated||'')}`;
 if(node.dataset.src!==src){node.dataset.src=src;node.src=src}
 const fw=frame.clientWidth,fh=frame.clientHeight,aspect=g.aspect||16/9;
 const full=g.left===0&&g.top===0&&g.width===1&&g.height===1;
 const pw=full?fw:Math.min(fw,fh*aspect),ph=full?fh:pw/aspect;
 const ox=(fw-pw)/2,oy=(fh-ph)/2;
 const bounds=full?['0','0','100%','100%']:
  [ox+g.left*pw,oy+g.top*ph,g.width*pw,g.height*ph].map(value=>value.toFixed(1)+'px');
 const box=bounds.join('|');
 if(node._box!==box){
  node._box=box;
  const [left,top,width,height]=bounds;
  Object.assign(node.style,{left,top,width,height});
 }
 const slide=personPhotoSlide(w,t,g.left*pw,g.top*ph,g.width*pw,g.height*ph,pw,ph);
 if(node.style.transform!==slide)node.style.transform=slide;
 if(node.style.opacity!==String(op))node.style.opacity=String(op);if(!node.classList.contains('on'))node.classList.add('on');
}

function personPairQuery(w,nlActive=true){
 return w?.partner_id?`&with=${encodeURIComponent(w.partner_id)}&with_index=${w.partner_index||0}&with_intro=${(w.partner_name_intro&&!nlActive)?1:0}&pair_style=framed-v29`:'';
}
function personMotionOverlay(frame,w,g,cam,t,op=1,nlActive=true){
 let box=$('#person-motion');
 const names=!!(!nlActive&&w&&(w.name_intro||w.partner_name_intro));
 if(!w||!g||(!cam&&!names&&!w.partner_id)){if(box&&box.classList.contains('on'))box.classList.remove('on');return}
 if(!box){box=document.createElement('div');box.id='person-motion';box.className='person-motion';
  box.innerHTML='<img class="pm-photo" alt=""><img class="pm-label" alt="">';frame.insertBefore(box,$('#editor-captions')||null)}
 const v=encodeURIComponent(personOverlayData().updated||''),base=`/api/projects/${P.id}/people/${w.person_id}/card.png?index=${w.photo_index||0}&intro=${(w.name_intro&&!nlActive)?1:0}${personPairQuery(w,nlActive)}&v=${v}`;
 const photo=box.querySelector('.pm-photo'),label=box.querySelector('.pm-label');
 if(photo.dataset.src!==base+'&layer=photo'){photo.dataset.src=base+'&layer=photo';photo.src=photo.dataset.src;
  if(names){label.dataset.src=base+'&layer=label';label.src=label.dataset.src;label.onerror=()=>{label.style.display='none'};label.onload=()=>{label.style.display=''}}
  else{label.style.display='none';label.removeAttribute('src');label.dataset.src=''}}
 const pw=frame.clientWidth,ph=frame.clientHeight;
 const slide=personPhotoSlide(w,t,0,0,pw,ph,pw,ph);
 if(box.style.transform!==slide)box.style.transform=slide;
 const next=cam?Cinematic.camTransform(cam,Cinematic.slotProgress(w.start_ms,w.end_ms,t,30)):'none';
 if(photo.style.transform!==next)photo.style.transform=next;
 const labelAlpha=names?1:0;
 if(label.style.opacity!==String(labelAlpha))label.style.opacity=String(labelAlpha);
 if(box.style.opacity!==String(op))box.style.opacity=String(op);if(!box.classList.contains('on'))box.classList.add('on');
}

/* ============================================================================
 * LIVE 60FPS ANIMATED NAME LABEL CANVAS OVERLAY + TIMELINE TRACK + INSPECTOR
 * ============================================================================ */
let _nlSelectedId=null;
let _nlLastKey='';

function activeAnimatedNameLabelAt(t){
 const data=personOverlayData();
 if(data.name_label_settings?.enabled===false)return null;
 const labels=data.animated_labels||[];
 for(const lb of labels){
  if(lb.enabled===false)continue;
  if(t>=Number(lb.start_s)&&t<Number(lb.end_s))return lb;
 }
 return null;
}

function _nlEaseOut(x){x=Math.max(0,Math.min(1,x));return 1-Math.pow(1-x,3)}
function _nlEaseIn(x){x=Math.max(0,Math.min(1,x));return x*x*x}
function _nlRgba(hex,a){
 const s=String(hex||'#F5F7FA').replace('#','');
 const full=s.length===3?s.split('').map(c=>c+c).join(''):s;
 const n=parseInt(full,16);
 if(Number.isNaN(n))return `rgba(245,247,250,${a.toFixed(3)})`;
 return `rgba(${(n>>16)&255},${(n>>8)&255},${n&255},${Math.max(0,Math.min(1,a)).toFixed(3)})`;
}
function _nlRoundRect(ctx,x,y,w,h,r){
 r=Math.max(0,Math.min(r,w/2,h/2));
 ctx.beginPath();
 ctx.moveTo(x+r,y);ctx.arcTo(x+w,y,x+w,y+h,r);ctx.arcTo(x+w,y+h,x,y+h,r);
 ctx.arcTo(x,y+h,x,y,r);ctx.arcTo(x,y,x+w,y,r);ctx.closePath();
}

function updateAnimatedNameLabelOverlay(t,frameEl=null){
 const frame=frameEl||$('#monitor-frame');if(!frame)return;
 let cvs=$('#animated-name-label-canvas');
 const lb=activeAnimatedNameLabelAt(t);
 if(!lb){
  if(cvs&&cvs.style.opacity!=='0'){cvs.style.opacity='0';_nlLastKey=''}
  return;
 }
 if(!cvs){
  cvs=document.createElement('canvas');
  cvs.id='animated-name-label-canvas';
  cvs.className='animated-name-label-canvas';
  Object.assign(cvs.style,{position:'absolute',inset:'0',width:'100%',height:'100%',pointerEvents:'none',zIndex:'6',transition:'none'});
  const captions=$('#editor-captions');
  frame.insertBefore(cvs,captions||null);
 }
 const dpr=Math.min(2,window.devicePixelRatio||1);
 const fw=Math.max(320,frame.clientWidth||960),fh=Math.max(180,frame.clientHeight||540);
 const cw=Math.round(fw*dpr),ch=Math.round(fh*dpr);
 if(cvs.width!==cw||cvs.height!==ch){cvs.width=cw;cvs.height=ch}

 const dur=Math.max(0.5,Number(lb.duration_s)||(lb.end_s-lb.start_s));
 const localT=Math.max(0,Math.min(dur,t-lb.start_s));
 const paintKey=`${lb.id}|${Math.round(localT*60)}|${cw}x${ch}|${lb.design}|${lb.text_color}|${lb.accent_color}|${lb.position}|${lb.background_opacity}|${lb.entrance_animation}|${lb.exit_animation}|${lb.duration_s}`;
 if(_nlLastKey===paintKey&&cvs.style.opacity==='1')return;
 _nlLastKey=paintKey;

 const ctx=cvs.getContext('2d');
 ctx.clearRect(0,0,cw,ch);

 const enterD=Math.min(0.56,dur*0.24),exitD=Math.min(0.46,dur*0.20);
 let p=1,phase='hold',activeAnim='hold';
 if(localT<enterD){p=_nlEaseOut(localT/Math.max(0.01,enterD));phase='enter';activeAnim=lb.entrance_animation||lb.animation||'line_reveal_slide'}
 else if(localT>dur-exitD){p=1-_nlEaseIn((localT-(dur-exitD))/Math.max(0.01,exitD));phase='exit';activeAnim=lb.exit_animation||'crisp_dissolve'}
 if(p<=0.004){cvs.style.opacity='0';return}
 cvs.style.opacity='1';

 const sc=ch/1080;
 const des=lb.design||'cinematic_editorial';
 const bgOp=Math.max(0,Math.min(1,(lb.background_opacity??82)/100));
 const alphaMul=['crisp_dissolve','glass_rise','letter_settle'].includes(activeAnim)?p:Math.min(1,p*1.45);
 const yOff=(['glass_rise','line_reveal_slide'].includes(activeAnim)?(1-p)*22*sc:0);
 const xSlide=(activeAnim==='staggered_name_role'?(1-p)*(phase==='enter'?-30:24)*sc:0);
 const roleP=(activeAnim==='staggered_name_role'&&phase==='enter')?_nlEaseOut(Math.max(0,(p-0.22)/0.78)):p;
 const lineProg=_nlEaseOut(Math.min(1,p*1.32));

 const nameRaw=String(lb.name||'').trim();
 const roleRaw=String(lb.role||'').trim().toUpperCase();
 const upperDesigns=['archival_paper_reveal','premium_kinetic_typography','minimal_cinematic_frame'];
 const nameDisp=upperDesigns.includes(des)?nameRaw.toUpperCase():nameRaw;

 const nameSize=Math.round((des==='premium_kinetic_typography'?50:des==='minimal_cinematic_frame'?38:42)*sc);
 const roleSize=Math.round(18*sc);
 const fontFam=des==='cinematic_editorial'?'Georgia, "Times New Roman", serif':(['archival_paper_reveal','premium_kinetic_typography'].includes(des)?'"Oswald", Impact, "Arial Narrow", sans-serif':'Inter, system-ui, -apple-system, sans-serif');
 const roleFam=['investigative_glass_panel','archival_paper_reveal','minimal_cinematic_frame'].includes(des)?'ui-monospace, SFMono-Regular, Menlo, monospace':'Inter, system-ui, sans-serif';

 ctx.font=`700 ${nameSize}px ${fontFam}`;
 const nameW=ctx.measureText(nameDisp).width;
 ctx.font=`700 ${roleSize}px ${roleFam}`;
 const roleW=roleRaw?ctx.measureText(roleRaw).width:0;

 const padX=28*sc,padY=16*sc;
 const boxW=Math.min(cw-120*sc,Math.max(nameW,roleW+28*sc,240*sc)+padX*2+18*sc);
 let boxH=nameSize+(roleRaw?roleSize+14*sc:0)+padY*2;
 if(des==='archival_paper_reveal')boxH+=22*sc;
 else if(des==='dual_layer_cinematic_reveal'&&roleRaw)boxH+=10*sc;

 const pos=lb.resolved_position||(lb.position==='auto'?'lower_left':lb.position)||'lower_left';
 const marginX=cw*0.058;
 const baseBottom=ch*(lb.lift_above_captions?0.735:0.855);
 let x0=marginX,y0=baseBottom-boxH+yOff;
 if(pos==='lower_right')x0=cw-marginX-boxW;
 else if(pos==='lower_center')x0=(cw-boxW)/2;
 else if(pos==='upper_left'){x0=marginX;y0=ch*0.105+yOff}

 ctx.save();
 if(activeAnim==='mask_wipe'&&p<0.999){
  const ww=boxW*_nlEaseOut(p);
  ctx.beginPath();
  ctx.rect(phase==='exit'?(x0+boxW-ww):x0,y0-10*sc,ww+12*sc,boxH+24*sc);
  ctx.clip();
 }

 let tc=lb.text_color||'#F5F7FA';
 if(des==='archival_paper_reveal'&&['#F5F7FA','#FFFFFF','#F8FAFC'].includes(tc.toUpperCase()))tc='#181512';
 const ac=lb.accent_color||'#E2B45A';

 if(des==='cinematic_editorial'){
  if(bgOp>0.01){
   const grad=ctx.createLinearGradient(x0,0,x0+boxW,0);
   grad.addColorStop(0,`rgba(8,11,18,${(0.72*bgOp*alphaMul).toFixed(3)})`);
   grad.addColorStop(1,'rgba(8,11,18,0)');
   ctx.fillStyle=grad;ctx.fillRect(x0,y0,boxW,boxH);
  }
  ctx.font=`700 ${nameSize}px ${fontFam}`;
  ctx.fillStyle=_nlRgba(tc,alphaMul);
  ctx.fillText(nameDisp,x0+14*sc+xSlide,y0+padY+nameSize*0.84);
  const ry=y0+padY+nameSize+8*sc;
  ctx.fillStyle=_nlRgba(ac,Math.min(1,p*1.5));
  ctx.fillRect(x0+14*sc,ry,(boxW-28*sc)*lineProg,Math.max(2,2.2*sc));
  if(roleRaw&&roleP>0.02){
   ctx.font=`700 ${roleSize}px ${roleFam}`;
   ctx.fillStyle=_nlRgba(ac,0.92*roleP*alphaMul);
   ctx.fillText(roleRaw,x0+14*sc+xSlide,ry+8*sc+roleSize*0.88);
  }
 }else if(des==='investigative_glass_panel'){
  const pw=activeAnim==='accent_bar_draw'?boxW*_nlEaseOut(Math.max(0,(p-0.12)/0.88)):boxW;
  _nlRoundRect(ctx,x0,y0,Math.max(8,pw),boxH,10*sc);
  ctx.fillStyle=`rgba(12,18,29,${(0.86*bgOp*alphaMul).toFixed(3)})`;ctx.fill();
  ctx.strokeStyle=`rgba(255,255,255,${(0.20*bgOp*alphaMul).toFixed(3)})`;ctx.lineWidth=Math.max(1,1.5*sc);ctx.stroke();
  const bh=(boxH-16*sc)*(activeAnim==='accent_bar_draw'?lineProg:1);
  _nlRoundRect(ctx,x0+10*sc,y0+8*sc,Math.max(4,6*sc),Math.max(4,bh),3*sc);
  ctx.fillStyle=_nlRgba(ac,Math.min(1,p*1.5));ctx.fill();
  ctx.font=`700 ${nameSize}px ${fontFam}`;ctx.fillStyle=_nlRgba(tc,alphaMul);
  ctx.fillText(nameDisp,x0+padX+4*sc+xSlide,y0+padY+nameSize*0.84);
  if(roleRaw&&roleP>0.02){
   ctx.font=`700 ${roleSize}px ${roleFam}`;ctx.fillStyle=_nlRgba(tc,0.76*roleP*alphaMul);
   ctx.fillText(roleRaw,x0+padX+4*sc+xSlide,y0+padY+nameSize+9*sc+roleSize*0.88);
  }
 }else if(des==='archival_paper_reveal'){
  ctx.fillStyle=`rgba(0,0,0,${(0.36*alphaMul).toFixed(3)})`;
  ctx.fillRect(x0+5*sc,y0+6*sc,boxW,boxH);
  ctx.fillStyle=`rgba(238,230,213,${(0.95*Math.max(0.35,bgOp)*alphaMul).toFixed(3)})`;
  ctx.fillRect(x0,y0,boxW,boxH);
  ctx.strokeStyle=`rgba(152,138,114,${(0.75*alphaMul).toFixed(3)})`;ctx.lineWidth=Math.max(1,1.5*sc);
  ctx.strokeRect(x0,y0,boxW,boxH);
  ctx.fillStyle=_nlRgba(ac,Math.min(1,p*1.5));
  ctx.fillRect(x0,y0,boxW*lineProg,Math.max(4,5*sc));
  let hdr='CASE RECORD // VERIFIED ID';
  if(activeAnim==='typewriter_tag'&&phase==='enter')hdr=hdr.slice(0,Math.max(1,Math.round(hdr.length*lineProg)));
  ctx.font=`700 ${Math.round(13*sc)}px ${roleFam}`;ctx.fillStyle=_nlRgba(ac,alphaMul);
  ctx.fillText(hdr,x0+padX,y0+22*sc);
  ctx.font=`700 ${nameSize}px ${fontFam}`;ctx.fillStyle=_nlRgba(tc,alphaMul);
  ctx.fillText(nameDisp,x0+padX+xSlide,y0+padY+18*sc+nameSize*0.84);
  if(roleRaw&&roleP>0.02){
   ctx.font=`700 ${roleSize}px ${roleFam}`;ctx.fillStyle=`rgba(62,54,45,${(0.92*roleP*alphaMul).toFixed(3)})`;
   ctx.fillText(roleRaw,x0+padX+xSlide,y0+padY+18*sc+nameSize+9*sc+roleSize*0.88);
  }
 }else if(des==='premium_kinetic_typography'){
  if(bgOp>0.05){
   const grad=ctx.createRadialGradient(x0+boxW*0.35,y0+boxH*0.5,10*sc,x0+boxW*0.45,y0+boxH*0.5,boxW*0.75);
   grad.addColorStop(0,`rgba(5,8,14,${(0.55*bgOp*alphaMul).toFixed(3)})`);
   grad.addColorStop(1,'rgba(5,8,14,0)');
   ctx.fillStyle=grad;ctx.fillRect(x0-16*sc,y0-12*sc,boxW+32*sc,boxH+24*sc);
  }
  const bw=Math.max(4,5*sc),bh=(boxH-12*sc)*lineProg;
  ctx.fillStyle=_nlRgba(ac,Math.min(1,p*1.5));
  ctx.fillRect(x0+6*sc,y0+6*sc,bw,bh);ctx.fillRect(x0+6*sc,y0+6*sc,18*sc,bw);
  ctx.font=`700 ${nameSize}px ${fontFam}`;
  ctx.fillStyle=`rgba(0,0,0,${(0.68*alphaMul).toFixed(3)})`;
  ctx.fillText(nameDisp,x0+26*sc+xSlide+2*sc,y0+8*sc+nameSize*0.86+2*sc);
  ctx.fillStyle=_nlRgba(tc,alphaMul);
  ctx.fillText(nameDisp,x0+26*sc+xSlide,y0+8*sc+nameSize*0.86);
  if(roleRaw&&roleP>0.02){
   ctx.font=`700 ${roleSize}px ${roleFam}`;
   ctx.fillStyle=_nlRgba(ac,0.95*roleP*alphaMul);
   ctx.fillText(roleRaw,x0+26*sc+xSlide,y0+8*sc+nameSize+9*sc+roleSize*0.88);
  }
 }else if(des==='minimal_cinematic_frame'){
  ctx.fillStyle=`rgba(9,13,20,${(0.74*bgOp*alphaMul).toFixed(3)})`;
  ctx.fillRect(x0,y0,boxW,boxH);
  ctx.strokeStyle=`rgba(255,255,255,${(0.12*alphaMul).toFixed(3)})`;ctx.lineWidth=1;ctx.strokeRect(x0,y0,boxW,boxH);
  const arm=15*sc*lineProg,thk=Math.max(2,2.5*sc);
  ctx.fillStyle=_nlRgba(ac,Math.min(1,p*1.5));
  for(const [cxC,cyC,sx,sy] of [[x0,y0,1,1],[x0+boxW,y0,-1,1],[x0,y0+boxH,1,-1],[x0+boxW,y0+boxH,-1,-1]]){
   ctx.fillRect(Math.min(cxC,cxC+sx*arm),Math.min(cyC,cyC+sy*thk),Math.abs(sx*arm),Math.abs(sy*thk));
   ctx.fillRect(Math.min(cxC,cxC+sx*thk),Math.min(cyC,cyC+sy*arm),Math.abs(sx*thk),Math.abs(sy*arm));
  }
  ctx.font=`700 ${nameSize}px ${fontFam}`;ctx.fillStyle=_nlRgba(tc,alphaMul);
  ctx.fillText(nameDisp,x0+padX+xSlide,y0+padY+nameSize*0.84);
  if(roleRaw&&roleP>0.02){
   ctx.font=`700 ${roleSize}px ${roleFam}`;ctx.fillStyle=_nlRgba(tc,0.78*roleP*alphaMul);
   ctx.fillText(roleRaw,x0+padX+xSlide,y0+padY+nameSize+10*sc+roleSize*0.88);
  }
 }else{
  const topH=nameSize+padY*2-4*sc,topW=Math.max(nameW+padX*2,220*sc);
  const slTop=(1-lineProg)*-26*sc,slBot=(1-roleP)*26*sc;
  _nlRoundRect(ctx,x0+slTop,y0,topW,topH,5*sc);
  ctx.fillStyle=`rgba(10,14,22,${(0.93*Math.max(0.25,bgOp)*alphaMul).toFixed(3)})`;ctx.fill();
  ctx.fillStyle=_nlRgba(ac,Math.min(1,p*1.5));ctx.fillRect(x0+slTop,y0,Math.max(4,5*sc),topH);
  ctx.font=`700 ${nameSize}px ${fontFam}`;ctx.fillStyle=_nlRgba(tc,alphaMul);
  ctx.fillText(nameDisp,x0+slTop+padX,y0+13*sc+nameSize*0.84);
  if(roleRaw&&roleP>0.02){
   const ribX=x0+18*sc+slBot,ribY=y0+topH-5*sc,ribPadX=14*sc,ribPadY=6*sc;
   _nlRoundRect(ctx,ribX,ribY,roleW+ribPadX*2,roleSize+ribPadY*2,4*sc);
   ctx.fillStyle=_nlRgba(ac,0.95*roleP*alphaMul);ctx.fill();
   ctx.font=`700 ${roleSize}px ${roleFam}`;ctx.fillStyle='rgba(14,17,24,0.98)';
   ctx.fillText(roleRaw,ribX+ribPadX,ribY+ribPadY+roleSize*0.84);
  }
 }
 ctx.restore();
}
window.updateAnimatedNameLabelOverlay=updateAnimatedNameLabelOverlay;

window.nlRenderTrack=function(){
 const track=$('#nl-timeline-track'),lbl=$('#nl-timeline-label');
 if(!track||!lbl)return;
 const data=personOverlayData();
 const active=(P?.edit_mode==='documentary')&&(data.name_label_settings?.enabled!==false);
 const labels=(data.animated_labels||[]).filter(x=>x.enabled!==false);
 if(!active||!labels.length){
  track.hidden=true;lbl.hidden=true;track.innerHTML='';
  return;
 }
 track.hidden=false;lbl.hidden=false;
 const z=typeof timelineZoom==='number'?timelineZoom:12;
 track.innerHTML=labels.map(lb=>{
  const left=Math.max(0,Number(lb.start_s)*z);
  const w=Math.max(22,(Number(lb.end_s)-Number(lb.start_s))*z);
  const sel=_nlSelectedId===lb.id?' is-selected':'';
  return `<button type="button" class="nl-track-pill${sel}" data-nl-id="${E(lb.id)}" style="left:${left.toFixed(1)}px;width:${w.toFixed(1)}px;--nl-accent:${E(lb.accent_color||'#E2B45A')}" title="${E(lb.name)}${lb.role?' · '+E(lb.role):''} (${E(lb.design_label||lb.design)}) — Click to customize" onclick="selectAnimatedNameLabel('${E(lb.id)}',event)"><span>${E(lb.name)}</span></button>`;
 }).join('');
};

window.selectAnimatedNameLabel=function(lid,ev){
 if(ev)ev.stopPropagation();
 _nlSelectedId=lid;
 const lb=(personOverlayData().animated_labels||[]).find(x=>x.id===lid);
 if(lb){
  const targetT=Number(lb.start_s)+Math.min(0.85,Math.max(0.35,(lb.end_s-lb.start_s)*0.3));
  if(P?.edit_mode==='documentary'&&typeof docSeekTimeline==='function')docSeekTimeline(targetT,false);
  else if(typeof seekEditor==='function')seekEditor(targetT,false);
 }
 window.nlRenderTrack?.();
 window.setInspectorContext?.('name_label',{labelId:lid});
};

window.renderNameLabelInspectorHTML=function(lid){
 const data=personOverlayData();
 const lb=(data.animated_labels||[]).find(x=>x.id===lid);
 if(!lb)return `<div class="cc-empty-note">Name label not found. Click a label on the Labels track.</div>`;
 const cat=data.name_label_catalogue||{designs:[],animations:[],positions:['auto','lower_left','lower_right','lower_center','upper_left']};
 const desOpts=(cat.designs||[]).map(d=>`<option value="${E(d.key)}" ${d.key===lb.design?'selected':''}>${E(d.label)}</option>`).join('');
 const entOpts=(cat.animations||[]).map(a=>`<option value="${E(a.key)}" ${a.key===(lb.entrance_animation||lb.animation)?'selected':''}>${E(a.label)}</option>`).join('');
 const extOpts=(cat.animations||[]).map(a=>`<option value="${E(a.key)}" ${a.key===(lb.exit_animation||'crisp_dissolve')?'selected':''}>${E(a.label)}</option>`).join('');
 const posOpts=(cat.positions||['auto','lower_left','lower_right','lower_center','upper_left']).map(p=>`<option value="${E(p)}" ${p===(lb.position||'auto')?'selected':''}>${E(p.replace(/_/g,' '))}</option>`).join('');
 const tc=/^#[0-9A-F]{6}$/i.test(lb.text_color||'')?lb.text_color:'#F5F7FA';
 const ac=/^#[0-9A-F]{6}$/i.test(lb.accent_color||'')?lb.accent_color:'#E2B45A';
 const bgOp=Math.round(Number(lb.background_opacity??82));
 return `<div class="cc-insp-section">
  <div class="cc-insp-head"><strong>${E(lb.name)}</strong><span>${lb.start_s.toFixed(1)}s · ${lb.duration_s.toFixed(1)}s</span></div>
  ${lb.role?`<p class="small" style="margin:0 0 8px;color:#9eb0c7">${E(lb.role)}</p>`:''}
  <label class="cc-field-stack"><span>Style</span><select onchange="patchSingleNameLabel('${E(lb.id)}',{design:this.value})">${desOpts}</select></label>
  <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:8px">
   <label class="cc-field-stack"><span>Text colour</span><input type="color" value="${E(tc)}" onchange="patchSingleNameLabel('${E(lb.id)}',{text_color:this.value})"></label>
   <label class="cc-field-stack"><span>Accent colour</span><input type="color" value="${E(ac)}" onchange="patchSingleNameLabel('${E(lb.id)}',{accent_color:this.value})"></label>
  </div>
  <label class="cc-field-stack" style="margin-top:8px"><span>Position</span><select onchange="patchSingleNameLabel('${E(lb.id)}',{position:this.value})">${posOpts}</select></label>
  <label class="cc-field-stack" style="margin-top:8px"><span>Background opacity · <b id="nl-bg-op-val">${bgOp}%</b></span>
   <input type="range" min="0" max="100" step="1" value="${bgOp}" oninput="const v=document.getElementById('nl-bg-op-val');if(v)v.textContent=this.value+'%'" onchange="patchSingleNameLabel('${E(lb.id)}',{background_opacity:Number(this.value)})">
  </label>
  <label class="cc-field-stack" style="margin-top:8px"><span>Entrance animation</span><select onchange="patchSingleNameLabel('${E(lb.id)}',{entrance_animation:this.value})">${entOpts}</select></label>
  <label class="cc-field-stack" style="margin-top:8px"><span>Exit animation</span><select onchange="patchSingleNameLabel('${E(lb.id)}',{exit_animation:this.value})">${extOpts}</select></label>
  <label class="cc-field-stack" style="margin-top:8px"><span>Display duration (s)</span>
   <input type="number" min="1.5" max="10" step="0.2" value="${Number(lb.duration_s).toFixed(1)}" onchange="patchSingleNameLabel('${E(lb.id)}',{duration_s:Number(this.value)})">
  </label>
  <div style="display:flex;gap:8px;margin-top:12px">
   <button type="button" class="button secondary" style="flex:1" onclick="patchSingleNameLabel('${E(lb.id)}',{action:'reset'})">Reset</button>
   <button type="button" class="button secondary" onclick="patchSingleNameLabel('${E(lb.id)}',{action:'remove'})">Hide</button>
  </div>
 </div>`;
};

/* Photo entrances, matching person_overlays.render_filters / photo_motion.py:
   fade in, or slide in from off-picture and settle (ease-out cubic); fade out at the
   end unless the next photo takes over directly. */
function personPhotoOpacity(w,t,legacyFade){
 const m=w.motion||{},ms=t*1000,len=Math.max(1,w.end_ms-w.start_ms);
 let a=1;
 if(m.entrance==='fade'&&m.enter_ms)a=Math.min(a,(ms-w.start_ms)/Math.min(m.enter_ms,len/3));
 else if(!m.entrance&&legacyFade)a=Math.min(a,(ms-w.start_ms)/legacyFade);
 if(m.exit==='fade'&&m.exit_ms)a=Math.min(a,(w.end_ms-ms)/Math.min(m.exit_ms,len/4));
 else if(!m.exit&&legacyFade)a=Math.min(a,(w.end_ms-ms)/legacyFade);
 return Math.max(0,Math.min(1,a));
}
function personPhotoSlide(w,t,x,y,cw,ch,pw,ph){
 const m=w?.motion||{};if(!m.enter_ms||!['left','right','top','bottom'].includes(m.entrance))return 'none';
 const p=Math.max(0,Math.min(1,(t*1000-w.start_ms)/m.enter_ms));if(p>=1)return 'none';
 const rest=Math.pow(1-p,3);   // 1 - easeOutCubic
 const dx=m.entrance==='left'?-(x+cw):m.entrance==='right'?pw-x:0;
 const dy=m.entrance==='top'?-(y+ch):m.entrance==='bottom'?ph-y:0;
 return `translate3d(${(dx*rest).toFixed(1)}px,${(dy*rest).toFixed(1)}px,0)`;
}

function animatedNameLabelsHTML(data){
 const labels=data?.animated_labels||[];
 const cfg=data?.name_label_settings||{enabled:true,default_design:'auto_vary',default_animation:'auto_vary',show_role:true,sfx_enabled:false};
 const cat=data?.name_label_catalogue||{designs:[],animations:[],positions:['auto','lower_left','lower_right','lower_center','upper_left']};
 const desOpts=(cur,allowAuto)=>(allowAuto?`<option value="auto_vary" ${cur==='auto_vary'?'selected':''}>Auto-Vary Designs</option>`:'')+
  (cat.designs||[]).map(d=>`<option value="${E(d.key)}" ${d.key===cur?'selected':''}>${E(d.label)}</option>`).join('');
 const animOpts=(cur,allowAuto)=>(allowAuto?`<option value="auto_vary" ${cur==='auto_vary'?'selected':''}>Auto-Vary Animations</option>`:'')+
  (cat.animations||[]).map(a=>`<option value="${E(a.key)}" ${a.key===cur?'selected':''}>${E(a.label)}</option>`).join('');
 const posOpts=(cur)=>(cat.positions||['auto','lower_left','lower_right','lower_center','upper_left']).map(p=>`<option value="${E(p)}" ${p===cur?'selected':''}>${E(p.replace(/_/g,' '))}</option>`).join('');

 return `<details class="animated-name-labels-panel" style="margin:10px 0"><summary><strong>Animated Name Labels &amp; Lower Thirds</strong> · ${labels.filter(x=>x.enabled!==false).length} active</summary>
  <div class="inline person-settings" style="margin:8px 0;gap:8px;flex-wrap:wrap">
   <label class="check"><input type="checkbox" ${cfg.enabled!==false?'checked':''} onchange="patchNameLabelSettings({enabled:this.checked})"> Enable Animated Name Labels</label>
   <label>Style <select onchange="patchNameLabelSettings({default_design:this.value})">${desOpts(cfg.default_design||'auto_vary',true)}</select></label>
   <label>Animation <select onchange="patchNameLabelSettings({default_animation:this.value})">${animOpts(cfg.default_animation||'auto_vary',true)}</select></label>
   <label class="check"><input type="checkbox" ${cfg.show_role!==false?'checked':''} onchange="patchNameLabelSettings({show_role:this.checked})"> Show verified role</label>
   <label class="check"><input type="checkbox" ${cfg.sfx_enabled===true?'checked':''} onchange="patchNameLabelSettings({sfx_enabled:this.checked})"> Subtle entrance tick</label>
  </div>
  ${labels.length?labels.map(lb=>`<div class="notice" style="margin:6px 0;padding:8px">
   <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap">
    <div><strong>${E(lb.name)}</strong>${lb.role?` · <span class="small">${E(lb.role)}</span>`:''} · <span class="small">${lb.start_s.toFixed(1)}s (${lb.duration_s.toFixed(1)}s)${lb.lift_above_captions?' · caption-safe lift':''}</span></div>
    <div style="display:flex;gap:4px">
     <button type="button" class="secondary small" onclick="patchSingleNameLabel('${E(lb.id)}',{enabled:${lb.enabled===false}})">${lb.enabled===false?'Enable':'Disable'}</button>
     <button type="button" class="secondary small" onclick="patchSingleNameLabel('${E(lb.id)}',{action:'regenerate'})">Next Style</button>
     <button type="button" class="secondary small" onclick="patchSingleNameLabel('${E(lb.id)}',{action:'remove'})">Remove</button>
    </div>
   </div>
   <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-top:6px">
    <label class="small">Name <input value="${E(lb.name)}" style="width:130px" onchange="patchSingleNameLabel('${E(lb.id)}',{name:this.value})"></label>
    <label class="small">Role <input value="${E(lb.role||'')}" style="width:110px" placeholder="Optional" onchange="patchSingleNameLabel('${E(lb.id)}',{role:this.value})"></label>
    <label class="small">Design <select onchange="patchSingleNameLabel('${E(lb.id)}',{design:this.value})">${desOpts(lb.design,false)}</select></label>
    <label class="small">Anim <select onchange="patchSingleNameLabel('${E(lb.id)}',{animation:this.value})">${animOpts(lb.animation,false)}</select></label>
    <label class="small">Pos <select onchange="patchSingleNameLabel('${E(lb.id)}',{position:this.value})">${posOpts(lb.position||'auto')}</select></label>
    <label class="small">Start(s) <input type="number" step="0.1" value="${lb.start_s}" style="width:64px" onchange="patchSingleNameLabel('${E(lb.id)}',{start_s:Number(this.value)})"></label>
    <label class="small">Dur(s) <input type="number" step="0.2" min="1.5" max="12" value="${lb.duration_s}" style="width:56px" onchange="patchSingleNameLabel('${E(lb.id)}',{duration_s:Number(this.value)})"></label>
   </div>
  </div>`).join(''):'<p class="small">Verified speaker &amp; featured-person introductions appear here automatically.</p>'}
  <form class="inline" style="margin-top:8px;gap:6px;flex-wrap:wrap" onsubmit="addCustomNameLabel(event)">
   <input name="name" required placeholder="Verified speaker / person name" style="width:180px">
   <input name="role" placeholder="Verified role (optional)" style="width:150px">
   <input name="start_s" type="number" step="0.1" min="0" value="1.0" style="width:74px" title="Start time (s)">
   <button type="submit" class="secondary">＋ Add Name Label</button>
  </form>
 </details>`;
}
function _nlRefreshLiveUI(){
 _nlLastKey='';
 window.nlRenderTrack?.();
 const d=window.docTimelineData;
 const t=P?.edit_mode==='documentary'?(d?.direct?(narrNode?.currentTime||0):(masterNode?.currentTime||0)):(typeof editorTime==='function'?editorTime():0);
 updateAnimatedNameLabelOverlay(t);
 if(typeof renderInspector==='function')renderInspector(true);
}
async function patchNameLabelSettings(patch){
 try{const r=await api(`/api/projects/${P.id}/name-labels/settings`,'PATCH',patch);P=r.project;updatePeopleCardOnly();_nlRefreshLiveUI();}catch(e){toast(e.message)}
}
async function patchSingleNameLabel(lid,patch){
 try{const r=await api(`/api/projects/${P.id}/name-labels/${encodeURIComponent(lid)}`,'PATCH',patch);P=r.project;updatePeopleCardOnly();_nlRefreshLiveUI();toast('Name label updated.');}catch(e){toast(e.message)}
}
async function addCustomNameLabel(ev){
 ev.preventDefault();const f=ev.currentTarget;
 try{const r=await api(`/api/projects/${P.id}/name-labels`,'POST',{name:f.elements.name.value,role:f.elements.role.value,start_s:Number(f.elements.start_s.value||0)});
  P=r.project;f.reset();updatePeopleCardOnly();_nlRefreshLiveUI();toast('Name label added.');}catch(e){toast(e.message)}
}

