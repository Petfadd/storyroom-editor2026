/**
 * Intelligent Cinematic Motion Graphics — editor UI.
 *
 * Adds a Motion button + dialog to the editor. The dialog:
 *   - shows enable/disable and auto/manual mode
 *   - runs context analysis on demand
 *   - presents ranked recommendations with full details
 *   - previews each sequence (rendered video) with playback/seeking
 *   - lets the user edit heading/body text, accept, reject or remove
 *   - never modifies narration, footage, SRT or timestamps
 */
(function () {
  'use strict';

  const TEMPLATES = {
    investigative_findings: 'Investigative Findings',
    chronological_timeline: 'Chronological Timeline',
    conflicting_accounts: 'Conflicting Accounts',
    legal_proceedings: 'Legal Proceedings',
    evidence_analysis: 'Evidence Analysis',
    case_turning_point: 'Case Turning Point',
  };

  let _state = null;   // last GET response
  let _analysis = null;
  let _selectedId = null;

  function _pid() {
    if (typeof P !== 'undefined' && P && P.id) return P.id;
    const m = (location.pathname || '').match(/\/editor\/([a-f0-9]{16})/);
    return m ? m[1] : null;
  }

  function _url(suffix) {
    const pid = _pid();
    if (!pid) throw new Error('No project ID available. Please open a project first.');
    return '/api/projects/' + pid + '/motion-graphics' + (suffix || '');
  }

  async function _fetchJSON(url, options) {
    const res = await fetch(url, Object.assign({ headers: { 'Content-Type': 'application/json' } }, options || {}));
    if (!res.ok) {
      const text = await res.text();
      throw new Error(text || ('HTTP ' + res.status));
    }
    return res.json();
  }

  // ---------- open / close ----------

  window.openMotionGraphics = async function openMotionGraphics() {
    if (!_pid()) {
      const dialog = document.getElementById('motion-graphics-dialog');
      if (dialog) {
        dialog.showModal();
        const body = document.getElementById('motion-graphics-body');
        if (body) body.innerHTML = '<div class="mg-status error">Open a project before using motion graphics.</div>';
      }
      return;
    }
    // Validate PID format (must be 16 hex chars)
    if (!/^[a-f0-9]{16}$/.test(P.id)) {
      const dialog = document.getElementById('motion-graphics-dialog');
      if (dialog) {
        dialog.showModal();
        const body = document.getElementById('motion-graphics-body');
        if (body) body.innerHTML = '<div class="mg-status error">Invalid project ID. Please reopen the project from the home page.</div>';
      }
      return;
    }
    const dialog = document.getElementById('motion-graphics-dialog');
    if (!dialog) return;
    dialog.showModal();
    await _load();
  };

  window.closeMotionGraphics = function closeMotionGraphics() {
    const dialog = document.getElementById('motion-graphics-dialog');
    if (dialog) dialog.close();
  };

  async function _load() {
    try {
      _state = await _fetchJSON(_url());
      _render();
    } catch (err) {
      const msg = String(err);
      let userMsg = msg;
      // Parse common backend errors
      if (msg.includes('Production not found')) {
        userMsg = 'This project was not found on disk. It may have been deleted or moved. Please return to the home page and reopen the project.';
      } else if (msg.includes('Failed to fetch') || msg.includes('NetworkError')) {
        userMsg = 'Could not connect to the Storyroom server. Is it still running?';
      }
      _body().innerHTML = '<div class="mg-status error">' + _escape(userMsg) + '</div>';
    }
  }

  function _body() { return document.getElementById('motion-graphics-body'); }

  // ---------- render ----------

  function _render() {
    const s = _state.settings;
    const body = _body();
    const enabled = !!s.enabled;
    const mode = s.mode || 'auto';
    const design = s.design || {};
    const categories=s.categories||{};
    const sfx=s.sfx||{};
    const seqs = (s.sequences || []).slice();
    const suggestions = (s.suggestions || []);

    body.innerHTML = `
      <div class="mg-workspace">
        <div>
          <fieldset class="mg-controls" style="margin-bottom:14px">
            <legend>Motion graphics</legend>
            <label style="flex-direction:row;align-items:center;gap:10px;font-size:12px;text-transform:none;letter-spacing:0;color:#eef2f7">
              <input type="checkbox" id="mg-enabled" ${enabled ? 'checked' : ''}>
              Enable motion graphics (optional; disabled by default)
            </label>
            <label style="margin-top:10px">
              Mode
              <select id="mg-mode">
                <option value="auto" ${mode === 'auto' ? 'selected' : ''}>Automatic — analyse the documentary</option>
                <option value="manual" ${mode === 'manual' ? 'selected' : ''}>Manual — place sequences by hand</option>
              </select>
            </label>
            <div class="mg-control-grid" style="margin-top:10px">
              <label>Placement<select id="mg-placement">
                ${[['automatic','Automatic'],['full_screen','Full screen'],['overlay','Contextual overlay'],['manual','Manual']].map(([v,n])=>`<option value="${v}" ${s.placement===v?'selected':''}>${n}</option>`).join('')}
              </select></label>
              <label>Frequency<select id="mg-frequency">
                ${['selective','balanced','detailed'].map(v=>`<option value="${v}" ${s.frequency===v?'selected':''}>${v[0].toUpperCase()+v.slice(1)}</option>`).join('')}
              </select></label>
            </div>
            <div class="mg-category-grid" style="display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-top:12px">
              ${Object.entries(TEMPLATES).map(([id,name])=>`<label style="flex-direction:row;align-items:center;text-transform:none;letter-spacing:0"><input type="checkbox" data-mg-category="${id}" ${categories[id]!==false?'checked':''}> ${name}</label>`).join('')}
            </div>
            <div style="border-top:1px solid #303743;margin-top:12px;padding-top:12px">
              <label style="flex-direction:row;align-items:center;text-transform:none;letter-spacing:0"><input type="checkbox" id="mg-sfx-enabled" ${sfx.enabled!==false?'checked':''}> Synchronised cinematic SFX</label>
              <label style="margin-top:8px">SFX gain (dB)<input id="mg-sfx-gain" type="number" min="-48" max="0" step="1" value="${Number(sfx.global_gain_db??-18)}"></label>
              <label style="flex-direction:row;align-items:center;text-transform:none;letter-spacing:0;margin-top:8px"><input type="checkbox" id="mg-sfx-speech" ${sfx.speech_aware!==false?'checked':''}> Speech-aware attenuation</label>
            </div>
          </fieldset>

          ${enabled ? `
          <div class="mg-actions" style="margin-bottom:14px">
            <button class="button primary" id="mg-analyse">Analyse documentary</button>
            <button class="button secondary" id="mg-add-manual">Add manually</button>
          </div>
          <div id="mg-analysis-box"></div>
          <div id="mg-recommended-box"></div>
          <h3 style="font-size:12px;letter-spacing:.1em;text-transform:uppercase;color:#aab4c2;margin:14px 0 8px">Approved sequences (${seqs.length})</h3>
          <div id="mg-sequences-box"></div>` : '<div class="mg-status">Motion graphics are disabled. Enable to begin.</div>'}
        </div>

        <div class="mg-preview-panel">
          ${enabled ? `
          <div class="mg-stage-shell">
            <div class="mg-stage">
              <video id="mg-preview-video" controls preload="metadata"></video>
              <div class="mg-empty" id="mg-preview-empty">Select a sequence to preview</div>
            </div>
          </div>
          <div class="mg-controls" style="margin-top:14px">
            <fieldset>
              <legend>Design</legend>
              <label>Global text size (%)<input id="mg-size" type="number" min="50" max="180" value="${Math.round((design.title_scale||1)*100)}"></label><label>Background
                <select id="mg-bg">
                  ${['charcoal', 'midnight', 'warm', 'neutral'].map(b => `<option value="${b}" ${design.background === b ? 'selected' : ''}>${b[0].toUpperCase() + b.slice(1)}</option>`).join('')}
                </select>
              </label>
              <div class="mg-control-grid" style="margin-top:10px">
                <label>Accent colour
                  <input type="color" id="mg-accent" value="${design.accent_color || '#DC656C'}">
                </label>
                <label>Text colour
                  <input type="color" id="mg-text" value="${design.text_color || '#F1F1EF'}">
                </label>
              </div>
              <label style="margin-top:10px">Motion
                <select id="mg-motion">
                  ${['adaptive', 'mask', 'rise', 'slide', 'soft'].map(m => `<option value="${m}" ${design.motion === m ? 'selected' : ''}>${m[0].toUpperCase() + m.slice(1)}</option>`).join('')}
                </select>
              </label>
            </fieldset>
            <div class="mg-actions" style="margin-top:10px">
              <button class="button secondary" id="mg-save-design">Save design</button>
            </div>
          </div>` : ''}
        </div>
      </div>`;

    const en = document.getElementById('mg-enabled');
    if (en) en.addEventListener('change', () => _patch({ enabled: en.checked }));
    const mo = document.getElementById('mg-mode');
    if (mo) mo.addEventListener('change', () => _patch({ mode: mo.value }));
    document.getElementById('mg-placement')?.addEventListener('change',e=>_patch({placement:e.target.value}));
    document.getElementById('mg-frequency')?.addEventListener('change',e=>_patch({frequency:e.target.value}));
    body.querySelectorAll('[data-mg-category]').forEach(box=>box.addEventListener('change',()=>{
      const next={...categories};body.querySelectorAll('[data-mg-category]').forEach(x=>next[x.dataset.mgCategory]=x.checked);_patch({categories:next});
    }));
    document.getElementById('mg-sfx-enabled')?.addEventListener('change',()=>_saveSfx());
    document.getElementById('mg-sfx-gain')?.addEventListener('change',()=>_saveSfx());
    document.getElementById('mg-sfx-speech')?.addEventListener('change',()=>_saveSfx());
    const an = document.getElementById('mg-analyse');
    if (an) an.addEventListener('click', _analyse);
    const am = document.getElementById('mg-add-manual');
    if (am) am.addEventListener('click', _addManual);
    const sd = document.getElementById('mg-save-design');
    if (sd) sd.addEventListener('click', _saveDesign);

    if (enabled) {
      _renderSequences(seqs);
      _renderAnalysis();
      _renderRecommended(suggestions);
    }
  }

  // ---------- Recommended Sequences ----------

  function _renderRecommended(suggestions) {
    const box = document.getElementById('mg-recommended-box');
    if (!box) return;
    if (!suggestions.length) {
      const hasCandidates = _state.analysis && (_state.analysis.candidates || []).length > 0;
      box.innerHTML = `
        <h3 style="font-size:12px;letter-spacing:.1em;text-transform:uppercase;color:#aab4c2;margin:14px 0 8px">Recommended sequences (0)</h3>
        <div class="mg-status">
          ${hasCandidates
            ? 'No candidate passed the editorial, timing and visual checks.'
            : 'No candidates detected. Import your narration SRT and production script, then click "Analyse documentary".'}
        </div>` + ((_state.analysis?.qc_failures || []).slice(0,8).map(f => `<div class="mg-status">${_escape(f.template)}: ${_escape(f.qc_reasons.join("; "))}</div>`).join(""));
      return;
    }
    box.innerHTML = `
      <h3 style="font-size:12px;letter-spacing:.1em;text-transform:uppercase;color:#aab4c2;margin:14px 0 8px">Recommended sequences (${suggestions.length})</h3>
      ${suggestions.map(sug => _renderRecommendationCard(sug)).join('')}`;
    box.querySelectorAll('button[data-act]').forEach(btn => {
      btn.addEventListener('click', () => _recAction(btn.dataset.act, btn.dataset.id));
    });
  }

  function _renderRecommendationCard(sug) {
    const content = sug.content || {};
    const title = content.title || content.kicker || TEMPLATES[sug.template] || sug.template;
    const dur = (sug.end_s - sug.start_s).toFixed(1);
    const passage = sug.narration_passage || '';
    const reason = sug.reason || '';
    const revealTimings = sug.reveal_timings || {};
    const elements = revealTimings.elements || [];

    // Build body description based on template
    let bodyDesc = '';
    if (sug.template === 'investigative_findings' && content.findings) {
      bodyDesc = content.findings.map((f, i) => {
        const el = elements.find(e => e.id === `finding_${i}`);
        const t = el ? ` @ ${el.at_s.toFixed(1)}s` : '';
        return `<div class="mg-rec-finding">• ${_escape(f)}<small>${t}</small></div>`;
      }).join('');
    } else if (sug.template === 'chronological_timeline' && content.events) {
      bodyDesc = content.events.map((e, i) => {
        const el = elements.find(ev => ev.id === `event_${i}_date`);
        const t = el ? ` @ ${el.at_s.toFixed(1)}s` : '';
        return `<div class="mg-rec-event"><b>${_escape(e.date)}</b>${t} — ${_escape(e.event)}</div>`;
      }).join('');
    } else if (sug.template === 'conflicting_accounts') {
      bodyDesc = `
        <div class="mg-rec-verified"><b>Verified:</b> ${_escape(content.verified || '')}</div>
        <div class="mg-rec-conflicting"><b>Conflicting:</b> ${_escape(content.conflicting || '')}</div>`;
    } else if (sug.template === 'legal_proceedings') {
      bodyDesc = `
        ${content.court ? `<div class="mg-rec-court">${_escape(content.court)}</div>` : ''}
        ${(content.charges || []).map(c => `<div class="mg-rec-charge">• ${_escape(c)}</div>`).join('')}
        ${content.verdict ? `<div class="mg-rec-verdict"><b>Verdict:</b> ${_escape(content.verdict)}</div>` : ''}
        ${content.sentencing ? `<div class="mg-rec-sentence"><b>Sentencing:</b> ${_escape(content.sentencing)}</div>` : ''}`;
    } else if (sug.template === 'evidence_analysis') {
      bodyDesc=(content.evidence||[]).map(e=>`<div class="mg-rec-finding">• ${_escape(e.text||e)} <small>${_escape(e.status||'')}</small></div>`).join('');
    } else if (sug.template === 'case_turning_point') {
      bodyDesc=`<div class="mg-rec-verdict"><b>${_escape(content.headline||content.development||'')}</b></div><div>${_escape(content.status||'')}</div>`;
    }

    return `
      <div class="mg-recommendation" data-id="${sug.id}">
        <div class="mg-rec-header">
          <span class="mg-rec-template">${TEMPLATES[sug.template] || sug.template}</span>
          <span class="mg-rec-time">${_formatTime(sug.start_s)} – ${_formatTime(sug.end_s)} (${dur}s)</span>
          <span class="mg-rec-score">${Math.round((sug.confidence??(sug.score||0)/100)*100)}% confidence · ${_escape(sug.placement||'full_screen')}</span>
        </div>
        <div class="mg-rec-passage">
          <small>Narration passage</small>
          <p>${_escape(passage)}</p>
        </div>
        <div class="mg-rec-heading">
          <small>Proposed heading</small>
          <b>${_escape(title)}</b>
        </div>
        <div class="mg-rec-body">${bodyDesc}</div>
        <div class="mg-rec-reason">
          <small>Why this animation</small>
          <p>${_escape(reason)}</p>
        </div>
        <div class="mg-rec-actions">
          <button data-act="preview" data-id="${sug.id}">▶ Preview</button>
          <button class="primary" data-act="accept" data-id="${sug.id}">✓ Approve</button>
          <button data-act="edit" data-id="${sug.id}">✎ Edit</button>
          <button class="danger" data-act="reject" data-id="${sug.id}">✗ Reject</button>
          <button data-act="regenerate" data-id="${sug.id}">↻ Regenerate</button>
        </div>
      </div>`;
  }

  // ---------- Approved sequences ----------

  function _renderSequences(seqs) {
    const box = document.getElementById('mg-sequences-box');
    if (!box) return;
    if (!seqs.length) {
      box.innerHTML = '<div class="mg-status">No sequences approved yet. Analyse the documentary or add one manually.</div>';
      return;
    }
    box.innerHTML = seqs.map(seq => {
      const content = seq.content || {};
      const title = content.title || content.kicker || TEMPLATES[seq.template] || seq.template;
      const bodyText = content.findings ? content.findings.map(x=>x.text||x).join(' · ') :
                       content.events ? content.events.map(e => e.date + ': ' + e.event).join(' · ') :
                       content.verified || (content.charges && content.charges.join(', ')) ||
                       (content.evidence&&content.evidence.map(x=>x.text||x).join(' · ')) || content.headline || '';
      const dur = (seq.end_s - seq.start_s).toFixed(1);
      const active = seq.id === _selectedId ? ' active' : '';
      return `
        <div class="mg-sequence${active}" data-id="${seq.id}">
          <small>${TEMPLATES[seq.template] || seq.template} · ${_formatTime(seq.start_s)} – ${_formatTime(seq.end_s)} (${dur}s)</small>
          <h4>${_escape(title)}</h4>
          <div class="mg-body-text">${_escape(bodyText)}</div>
          <div class="mg-seq-actions">
            <button data-act="preview" data-id="${seq.id}">Preview</button>
            <button data-act="edit" data-id="${seq.id}">Edit</button>
            <button class="danger" data-act="remove" data-id="${seq.id}">Remove</button>
          </div>
        </div>`;
    }).join('');
    box.querySelectorAll('button[data-act]').forEach(btn => {
      btn.addEventListener('click', () => _seqAction(btn.dataset.act, btn.dataset.id));
    });
  }

  // ---------- Analysis summary ----------

  function _renderAnalysis() {
    const box = document.getElementById('mg-analysis-box');
    if (!box) return;
    const analysis = _state.analysis;
    if (!analysis) { box.innerHTML = ''; return; }
    const s = analysis.summary || {};
    box.innerHTML = `
      <div class="mg-analysis">
        <b>${s.narration_blocks || s.narration_beats || 0}</b> narration blocks ·
        <b>${s.candidates || 0}</b> candidates ·
        <b>${s.excluded || 0}</b> excluded ·
        <b>${s.recommended || 0}</b> recommended · <b>${(analysis.qc_failures || []).length}</b> filtered template checks
        <details><summary>Analysis decisions</summary>${(analysis.qc_failures || []).map(f=>`<div>${_escape(f.template)}: ${_escape(f.qc_reasons.join("; "))}</div>`).join('')}</details>
      </div>`;
  }

  // ---------- actions ----------

  async function _patch(values) {
    try {
      _state = { ..._state, ...await _fetchJSON(_url(), { method: 'PATCH', body: JSON.stringify(values) }) };
      if (P?.id === _pid()) P.motion_graphics = _state.settings;
      window.mgRenderTrack?.();
      if(typeof docUpdatePosition==='function'&&P?.edit_mode==='documentary')docUpdatePosition();
      _render();
    } catch (err) {
      _toast('Could not save: ' + err.message);
    }
  }

  async function _analyse() {
    const btn = document.getElementById('mg-analyse');
    if (btn) { btn.disabled = true; btn.textContent = 'Analysing…'; }
    try {
      const data = await _fetchJSON(_url('/analyse'), { method: 'POST' });
      _state.analysis = data.analysis;
      _state.settings.suggestions = data.suggestions;
      _state.signature = data.signature;
      _render();
    } catch (err) {
      _toast('Analysis failed: ' + err.message);
      if (btn) { btn.disabled = false; btn.textContent = 'Analyse documentary'; }
    }
  }

  function _recAction(act, id) {
    const suggestions = _state.settings.suggestions || [];
    const seq = suggestions.find(s => s.id === id);
    if (!seq) return;
    if (act === 'preview') { if(seq.template==='smart_label'&&seq.design?.label_position==='unverified'){closeMotionGraphics();docSeekTimeline(seq.start_s,false);_toast('Review footage across the label range, then reopen Motion and Edit.');return;} return _previewSequence(id, suggestions); }
    if (act === 'accept') {
      if(seq.template==='smart_label' && (!seq.design?.label_position || seq.design.label_position==='unverified')) { _toast('Review footage, then use Edit to choose a safe position before approval.'); return; }
      if((_state.settings.sequences||[]).some(s=>s.start_s<seq.end_s&&s.end_s>seq.start_s)){_toast('Overlapping motion clip. Remove the conflicting clip before approving.');return;}
      const accepted = { ...seq };
      delete accepted.score; delete accepted.beat; delete accepted.act;
      delete accepted.information_density;
      
      const current = _state.settings.sequences || [];
      return _patch({ sequences: current.concat([accepted]), suggestions: suggestions.filter(s => s.id !== id) });
    }
    if (act === 'reject') {
      return _patch({ suggestions: suggestions.filter(s => s.id !== id) });
    }
    if (act === 'edit') {
      return _editSequence(seq,'suggestions');
    }
    if (act === 'regenerate') {
      // Re-analyse to refresh suggestions
      return _analyse();
    }
  }

  function editLabel(seq,key) {
    const title=prompt('Label text',seq.content.title);if(title===null)return;
    const pos=prompt('After checking the actual footage throughout this range, choose upper-left, upper-right, lower-left, lower-right. Cancel if unsafe.',(seq.design?.label_position==='unverified'?seq.suggested_position:seq.design?.label_position)||'unverified');
    if(!['upper-left','upper-right','lower-left','lower-right'].includes(pos))return;
    const raw=prompt('Individual text size (50–180%)',String(Math.round((seq.design?.title_scale||_state.settings.design.title_scale||1)*100)));if(raw===null)return;
    const scale=Number(raw)/100;if(!Number.isFinite(scale)||scale<.5||scale>1.8)return;
    return _patch({[key]:_state.settings[key].map(s=>s.id===seq.id?{...s,content:{...s.content,title},design:{...s.design,label_position:pos,title_scale:scale}}:s)});
  }
  function _seqAction(act, id) {
    if (act === 'preview') return _previewSequence(id);
    if (act === 'remove') {
      if (!confirm('Remove this motion graphics sequence? Original footage is preserved.')) return;
      const seqs = (_state.settings.sequences || []).filter(s => s.id !== id);
      return _patch({ sequences: seqs });
    }
    if (act === 'edit') {
      const seq = (_state.settings.sequences || []).find(s => s.id === id);
      if (!seq) return;
      return _editSequence(seq,'sequences');
    }
  }

  async function _previewSequence(id, pool) {
    const seqs = pool || (_state.settings.sequences || []).concat(_state.settings.suggestions || []);
    const seq = seqs.find(s => s.id === id);
    if (!seq) return;
    try {
      const result = await _fetchJSON(_url('/preview'), { method: 'POST', body: JSON.stringify({ id }) });
      _selectedId = id;
      _pollPreview(result.url);
    } catch (err) {
      _toast('Preview failed: ' + err.message);
    }
  }

  function _pollPreview(url) {
    const video = document.getElementById('mg-preview-video');
    const empty = document.getElementById('mg-preview-empty');
    if (!video) return;
    let attempts = 0;
    const tick = async () => {
      if(!video.isConnected)return;
      attempts++;
      try {
        const head = await fetch(url, { method: 'HEAD' });
        if(head.status===400){if(empty)empty.textContent='Preview rendering failed. Check server log.';return;}
        if (head.ok) {
          video.src = url + '?t=' + Date.now();
          video.style.display = 'block';
          if (empty) empty.style.display = 'none';
          return;
        }
      } catch (_) { /* ignore */ }
      if (attempts < 150) setTimeout(tick, 800);
      else if (empty) { empty.textContent = 'Preview timed out'; empty.style.display = 'flex'; }
    };
    if (empty) { empty.textContent = 'Rendering preview…'; empty.style.display = 'flex'; }
    video.style.display = 'none';
    tick();
  }

  // Program monitor and timeline use the same approved sequence assets as review.
  const liveCache = new Map(); let liveKey = '', trackKey = '';
  let liveQueue = Promise.resolve();
  function liveAsset(seq, settings, pid) {
    const key=JSON.stringify([pid,seq,settings.design]);
    if(!liveCache.has(key)) {
      const entry={url:null,error:null}; liveCache.set(key,entry);
      liveQueue=liveQueue.catch(()=>{}).then(async()=>{
        try {
          if(P?.id!==pid)return;
          const result=await _fetchJSON('/api/projects/'+pid+'/motion-graphics/preview',{method:'POST',body:JSON.stringify({id:seq.id})});
          for(let i=0;i<180;i++) {
            if(P?.id!==pid)return;
            const r=await fetch(result.url,{method:'HEAD'});
            if(r.ok){entry.url=result.url;window.mgRenderTrack?.();if(typeof docUpdatePosition==='function'&&P?.id===pid)docUpdatePosition();return;}
            if(r.status===400)throw Error('Preview rendering failed');
            await new Promise(r=>setTimeout(r,1000));
          }
          throw Error('Preview timed out');
        } catch(e){entry.error=e.message;window.mgRenderTrack?.();}
      });
    }
    return liveCache.get(key);
  }
  window.mgRenderTrack=function(){
    const settings=P?.motion_graphics||{}, seqs=settings.enabled?(settings.sequences||[]):[];
    const visible=P?.edit_mode==='documentary'&&!!settings.enabled;
    const track=document.getElementById('mg-timeline-track'),label=document.getElementById('mg-timeline-label');
    if(!track||!label)return;
    track.hidden=label.hidden=!visible;
    const entries=visible?seqs.map(s=>liveAsset(s,settings,P.id)):[];
    const key=JSON.stringify([P?.id,visible,timelineZoom,seqs,entries]);
    if(key===trackKey)return;trackKey=key;track.replaceChildren();
    seqs.forEach((s,i)=>{
      if(!visible)return;
      const b=document.createElement('button');b.type='button';b.className='mg-timeline-clip'+(s.template==='smart_label'?' mg-label-clip':'');
      b.style.left=s.start_s*timelineZoom+'px';b.style.width=Math.max(3,(s.end_s-s.start_s)*timelineZoom-1)+'px';
      const status=entries[i].error?'Preview failed':entries[i].url?'Ready':'Preparing preview';
      b.textContent='MG'+String(i+1).padStart(2,'0')+' · '+(s.content.title||s.template);
      b.title=b.textContent+' | '+s.start_s.toFixed(2)+'–'+s.end_s.toFixed(2)+'s | '+status;
      b.onclick=async e=>{e.stopPropagation();docSeekTimeline(s.start_s,false);await window.openMotionGraphics();_previewSequence(s.id);};
      track.append(b);
    });
  };
  window.mgSyncMonitor=function(t,playing,kind){
    const video=document.getElementById('mg-program-video');if(!video)return;
    const settings=P?.motion_graphics||{};
    const seq=settings.enabled&&kind==='narration'?(settings.sequences||[]).find(s=>t>=s.start_s&&t<s.end_s):null;
    const entry=seq?liveAsset(seq,settings,P.id):null;
    if(!entry?.url){video.style.display='none';video.pause();return;}
    if(liveKey!==entry.url){liveKey=entry.url;video.src=entry.url;video.onloadeddata=()=>{if(typeof docUpdatePosition==='function')docUpdatePosition();};}
    const local=t-seq.start_s;
    if(video.readyState>=1&&Math.abs(video.currentTime-local)>(playing?.08:.025))try{video.currentTime=local;}catch(_){}
    video.style.display=video.readyState>=2?'block':'none';
    const fade=Math.min(.12,(seq.end_s-seq.start_s)/6);
    video.style.opacity=String(Math.max(0,Math.min(1,local/fade,(seq.end_s-t)/fade)));
    if(playing&&video.paused)video.play().catch(()=>{});else if(!playing&&!video.paused)video.pause();
  };
  function _addManual() {
    const template = prompt('Template ('+Object.keys(TEMPLATES).join(', ')+'):', 'investigative_findings');
    if (!template || !TEMPLATES[template]) return;
    const start_s = parseFloat(prompt('Start time (seconds from film start):', '60') || '60');
    const end_s = parseFloat(prompt('End time (seconds from film start):', '75') || '75');
    if (!(start_s >= 0 && end_s > start_s + 3)) { _toast('Invalid time range.'); return; }
    const title = prompt('Heading/title:', 'Manual entry') || 'Manual entry';
    const id = 'mg_' + Math.random().toString(16).slice(2, 14);
    const seq = {
      id, template, start_s, end_s,
      content: { title, kicker: TEMPLATES[template], findings: ['Finding 1', 'Finding 2'],
                 events: [{ date: 'Date', event: 'Event' }],
                 verified: 'Verified statement', conflicting: 'Conflicting statement',
                 charges: ['Charge as filed'], verdict: '', sentencing: '',
                 evidence:[{text:'Documented evidence point',status:'DOCUMENTED'}],headline:'Documented development',status:'CONFIRMED' },
      placement:'full_screen',sfx_events:[]
    };
    const current = _state.settings.sequences || [];
    _patch({ sequences: current.concat([seq]) });
  }

  function _editSequence(seq,key){
    const start=prompt('Timeline IN (seconds)',String(seq.start_s));if(start===null)return;
    const end=prompt('Timeline OUT (seconds)',String(seq.end_s));if(end===null)return;
    const placement=prompt('Placement: full_screen, overlay or manual',seq.placement||'full_screen');if(placement===null)return;
    if(!['full_screen','overlay','manual'].includes(placement)){_toast('Invalid placement.');return;}
    let content,sfx;
    try{
      const raw=prompt('Edit case-specific animation content (JSON)',JSON.stringify(seq.content,null,2));if(raw===null)return;content=JSON.parse(raw);
      const sound=prompt('Edit synchronised SFX events (JSON)',JSON.stringify(seq.sfx_events||[],null,2));if(sound===null)return;sfx=JSON.parse(sound);
    }catch(e){_toast('The edited JSON is invalid: '+e.message);return;}
    const a=Number(start),b=Number(end);if(!Number.isFinite(a)||!Number.isFinite(b)||a<0||b-a<3){_toast('The animation must be at least 3 seconds.');return;}
    const next=_state.settings[key].map(x=>x.id===seq.id?{...x,start_s:a,end_s:b,placement,content,sfx_events:sfx}:x);
    return _patch({[key]:next});
  }

  async function _saveDesign() {
    const bg = document.getElementById('mg-bg').value;
    const accent = document.getElementById('mg-accent').value;
    const text = document.getElementById('mg-text').value;
    const motion = document.getElementById('mg-motion').value;
    await _patch({ design: { background: bg, accent_color: accent, text_color: text, motion, title_scale: Math.max(.5,Math.min(1.8,Number(document.getElementById('mg-size').value)/100||1)), body_scale: Math.max(.5,Math.min(1.8,Number(document.getElementById('mg-size').value)/100||1)) } });
  }

  async function _saveSfx(){
    const enabled=!!document.getElementById('mg-sfx-enabled')?.checked;
    const speech_aware=!!document.getElementById('mg-sfx-speech')?.checked;
    const global_gain_db=Math.max(-48,Math.min(0,Number(document.getElementById('mg-sfx-gain')?.value)||-18));
    await _patch({sfx:{enabled,global_gain_db,speech_aware}});
  }

  // ---------- helpers ----------

  function _formatTime(s) {
    s = Math.max(0, Math.floor(s));
    const m = Math.floor(s / 60); const sec = s % 60;
    return m + ':' + String(sec).padStart(2, '0');
  }

  function _escape(s) {
    return String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  function _toast(msg) {
    if (window.showToast) window.showToast(msg);
    else { const box=document.getElementById('mg-analysis-box'); if(box) box.textContent=msg; else alert(msg); }
  }
})();


