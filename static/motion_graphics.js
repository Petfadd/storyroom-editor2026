/**
 * Storyroom Editor — Intelligent Cinematic Motion Graphics & Synchronised SFX UI.
 *
 * Provides full editorial control over the 6 master reference motion-graphics
 * categories, word-synchronised element timings, verified People/project photo
 * selection, non-destructive placement, and frame-accurate cinematic SFX mixing.
 */
(function () {
  'use strict';

  const TEMPLATES = {
    investigative_findings: '01 · Investigative Findings',
    chronological_timeline: '02 · Chronological Timeline',
    conflicting_accounts:   '03 · Conflicting Accounts',
    legal_proceedings:      '04 · Legal Proceedings',
    evidence_analysis:      '05 · Evidence Analysis',
    case_turning_point:     '06 · Case Turning Point',
    person_dossier:         '07 · Person / Suspect Dossier',
    audio_transcript:       '08 · 911 / Wiretap Verbatim Callout',
    message_thread:         '09 · Forensic SMS / Phone Extraction',
    location_distance:      '10 · Location & Travel Window',
    financial_trail:        '11 · Financial / Policy Money Trail',
  };

  let _state = null;
  let _selectedId = null;
  let _editingTarget = null; // { id, listKey: 'sequences' | 'suggestions' }
  let _sfxAudio = null;
  let _pollToken = 0;

  function _pid() {
    if (typeof P !== 'undefined' && P && P.id) return P.id;
    const m = (location.pathname || '').match(/\/editor\/([a-f0-9]{16})/);
    return m ? m[1] : null;
  }

  function _url(suffix) {
    const pid = _pid();
    if (!pid) throw new Error('No project ID available. Open a project first.');
    return '/api/projects/' + pid + '/motion-graphics' + (suffix || '');
  }

  async function _fetchJSON(url, options) {
    const res = await fetch(url, Object.assign({ headers: { 'Content-Type': 'application/json' } }, options || {}));
    if (!res.ok) {
      let text = await res.text();
      try {
        const parsed = JSON.parse(text);
        if (parsed && (parsed.error || parsed.description || parsed.message)) {
          text = parsed.error || parsed.description || parsed.message;
        }
      } catch (_) { /* plain text */ }
      throw new Error(text || ('HTTP ' + res.status));
    }
    return res.json();
  }

  function _playSfxSample(filename, gainDb) {
    if (!filename) return;
    try {
      if (_sfxAudio) { _sfxAudio.pause(); _sfxAudio = null; }
      const audio = new Audio('/api/motion-graphics/sfx/' + encodeURIComponent(filename));
      const db = Number.isFinite(Number(gainDb)) ? Number(gainDb) : -6;
      audio.volume = Math.max(0.05, Math.min(1.0, Math.pow(10, Math.min(0, db) / 20)));
      _sfxAudio = audio;
      audio.play().catch(err => _toast('Audio playback blocked: ' + err.message));
    } catch (err) {
      _toast('Could not play SFX sample: ' + err.message);
    }
  }

  // ---------- open / close ----------

  window.openMotionGraphics = async function openMotionGraphics() {
    const dialog = document.getElementById('motion-graphics-dialog');
    if (!dialog) return;
    const pid = _pid();
    if (!pid || !/^[a-f0-9]{16}$/.test(pid)) {
      dialog.showModal();
      const body = document.getElementById('motion-graphics-body');
      if (body) body.innerHTML = '<div class="mg-status error">Open a valid project before configuring motion graphics.</div>';
      return;
    }
    if (!dialog.open) dialog.showModal();
    await _load();
  };

  window.closeMotionGraphics = function closeMotionGraphics() {
    if (_sfxAudio) { _sfxAudio.pause(); _sfxAudio = null; }
    const vid = document.getElementById('mg-preview-video');
    if (vid) vid.pause();
    const dialog = document.getElementById('motion-graphics-dialog');
    if (dialog && dialog.open) dialog.close();
  };

  async function _load() {
    try {
      _state = await _fetchJSON(_url());
      _render();
    } catch (err) {
      const msg = String(err.message || err);
      _body().innerHTML = '<div class="mg-status error">' + _escape(msg) + '</div>';
    }
  }

  function _body() { return document.getElementById('motion-graphics-body'); }

  function _findSeq(id) {
    const s = (_state && _state.settings) || {};
    for (const item of (s.sequences || [])) if (item.id === id) return { seq: item, listKey: 'sequences' };
    for (const item of (s.suggestions || [])) if (item.id === id) return { seq: item, listKey: 'suggestions' };
    return null;
  }

  // ---------- main render ----------

  function _render() {
    const s = _state.settings;
    const catMeta = _state.catalogue || {};
    const sfxList = catMeta.sfx_catalogue || [];
    const body = _body();
    if (!body) return;

    const enabled = !!s.enabled;
    const mode = s.mode || 'auto';
    const design = s.design || {};
    const adaptive = design.adaptive || {};
    const adaptiveCat = catMeta.adaptive_catalog || {};
    const allPalettes = adaptiveCat.palettes || [];
    const allIcons = adaptiveCat.icons || [];
    const allTextures = adaptiveCat.textures || [];
    const allTreatments = adaptiveCat.photo_treatments || [];
    const undoCount = Number(catMeta.undo_count || (s.styling_undo_stack || []).length || 0);
    const categories = s.categories || {};
    const sfx = s.sfx || {};
    const seqs = s.sequences || [];
    const suggestions = s.suggestions || [];

    body.innerHTML = `
      <div class="mg-workspace">
        <div class="mg-left-col">
          <fieldset class="mg-controls" style="margin-bottom:14px">
            <legend>Engine &amp; Editorial Controls</legend>
            <label class="mg-row-check" style="font-size:12.5px;font-weight:600;color:#eef2f7">
              <input type="checkbox" id="mg-enabled" ${enabled ? 'checked' : ''}>
              Enable Intelligent Motion Graphics &amp; Synchronised SFX
            </label>

            <div class="mg-control-grid" style="margin-top:10px">
              <label>Workflow Mode
                <select id="mg-mode">
                  <option value="auto" ${mode === 'auto' ? 'selected' : ''}>Automatic — contextual documentary analysis</option>
                  <option value="manual" ${mode === 'manual' ? 'selected' : ''}>Manual — place &amp; curate sequences</option>
                </select>
              </label>
              <label>Placement Mode
                <select id="mg-placement">
                  ${[
                    ['automatic', 'Automatic (face/caption/card-aware)'],
                    ['full_screen', 'Full-screen analytical chapter'],
                    ['overlay', 'Contextual overlay over footage'],
                    ['manual', 'Manual per-sequence'],
                  ].map(([v, n]) => `<option value="${v}" ${s.placement === v ? 'selected' : ''}>${n}</option>`).join('')}
                </select>
              </label>
            </div>

            <div class="mg-control-grid" style="margin-top:10px">
              <label>Editorial Frequency
                <select id="mg-frequency">
                  <option value="selective" ${s.frequency === 'selective' ? 'selected' : ''}>Selective — highest-value moments only</option>
                  <option value="balanced" ${(s.frequency || 'balanced') === 'balanced' ? 'selected' : ''}>Balanced — recommended documentary pacing</option>
                  <option value="detailed" ${s.frequency === 'detailed' ? 'selected' : ''}>Detailed — thorough analytical coverage</option>
                </select>
              </label>
              <label>Export Resolution
                <select id="mg-render-res">
                  <option value="match_export" ${(s.render?.resolution || 'match_export') === 'match_export' ? 'selected' : ''}>Match final export (1080p / 2K / 4K)</option>
                  <option value="preview" ${s.render?.resolution === 'preview' ? 'selected' : ''}>Fast draft preview</option>
                </select>
              </label>
            </div>

            <div style="border-top:1px solid #28303d;margin-top:12px;padding-top:10px">
              <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:8px;flex-wrap:wrap">
                <small style="font-size:10px;letter-spacing:.09em;text-transform:uppercase;color:#9eb4d4;font-weight:700">Adaptive Cinematic Visual Styling</small>
                <div style="display:flex;gap:6px;flex-wrap:wrap">
                  <button type="button" class="button secondary" id="mg-styling-shuffle-all" style="padding:3px 8px;font-size:10px" title="Shuffle suitable palettes across unlocked sequences">↻ Shuffle Episode Palettes</button>
                  <button type="button" class="button secondary" id="mg-styling-undo" style="padding:3px 8px;font-size:10px" ${undoCount ? '' : 'disabled'}>↶ Undo Styling${undoCount ? ` (${undoCount})` : ''}</button>
                  <button type="button" class="button secondary" id="mg-styling-reset-all" style="padding:3px 8px;font-size:10px">Reset All to Auto</button>
                </div>
              </div>
              <div class="mg-control-grid" style="margin-bottom:8px">
                <label>Episode Theme
                  <select id="mg-episode-theme">
                    <option value="classic" ${(design.episode_theme || 'classic') === 'classic' ? 'selected' : ''}>Classic Casefile (Recommended Default)</option>
                    <option value="auto_vary" ${design.episode_theme === 'auto_vary' ? 'selected' : ''}>Auto-Vary Episode Looks</option>
                    <option value="archival_paper" ${design.episode_theme === 'archival_paper' ? 'selected' : ''}>Archival Paper · Warm Broadsheet</option>
                    <option value="noir_dossier" ${design.episode_theme === 'noir_dossier' ? 'selected' : ''}>Noir Dossier · Sodium Amber</option>
                    <option value="cold_case_slate" ${design.episode_theme === 'cold_case_slate' ? 'selected' : ''}>Cold Case Slate · Steel Cyan</option>
                    <option value="forensic_emerald" ${design.episode_theme === 'forensic_emerald' ? 'selected' : ''}>Forensic Emerald · Phosphor</option>
                    <option value="courtroom_brass" ${design.episode_theme === 'courtroom_brass' ? 'selected' : ''}>Courtroom Brass · Judicial Gold</option>
                  </select>
                </label>
                <label>Colour Strategy
                  <select id="mg-ad-strategy">
                    <option value="adaptive" ${(adaptive.color_strategy || 'adaptive') === 'adaptive' ? 'selected' : ''}>Intelligent context-adaptive</option>
                    <option value="episode_theme" ${adaptive.color_strategy === 'episode_theme' ? 'selected' : ''}>Episode theme unified</option>
                    <option value="episode_locked" ${adaptive.color_strategy === 'episode_locked' ? 'selected' : ''}>Episode locked palette</option>
                  </select>
                </label>
              </div>
              <div class="mg-control-grid" style="margin-bottom:8px;grid-template-columns:1fr 1fr 1fr">
                <label>Visual Variation
                  <select id="mg-ad-variation">
                    <option value="low" ${adaptive.variation_intensity === 'low' ? 'selected' : ''}>Low (tight unified range)</option>
                    <option value="medium" ${adaptive.variation_intensity === 'medium' ? 'selected' : ''}>Medium</option>
                    <option value="medium_high" ${(adaptive.variation_intensity || 'medium_high') === 'medium_high' ? 'selected' : ''}>Medium-high (Default)</option>
                    <option value="high" ${adaptive.variation_intensity === 'high' ? 'selected' : ''}>High (chapter-distinct)</option>
                  </select>
                </label>
                <label>Icon Selection
                  <select id="mg-ad-icons">
                    <option value="context_aware" ${(adaptive.icon_mode || 'context_aware') === 'context_aware' ? 'selected' : ''}>Context-aware</option>
                    <option value="minimal" ${adaptive.icon_mode === 'minimal' ? 'selected' : ''}>Minimal</option>
                    <option value="off" ${adaptive.icon_mode === 'off' ? 'selected' : ''}>Off</option>
                  </select>
                </label>
                <label>Background Textures
                  <select id="mg-ad-textures">
                    <option value="adaptive" ${(adaptive.texture_mode || 'adaptive') === 'adaptive' ? 'selected' : ''}>Adaptive</option>
                    ${allTextures.map(tx => `<option value="${_escape(tx.key)}" ${adaptive.texture_mode === tx.key ? 'selected' : ''}>${_escape(tx.label)}</option>`).join('')}
                  </select>
                </label>
              </div>
              <div class="mg-control-grid" style="margin-bottom:10px">
                <label>Episode-Wide Palette Override
                  <select id="mg-ad-ep-palette">
                    <option value="" ${!adaptive.episode_palette ? 'selected' : ''}>None — adapt intelligently per moment</option>
                    ${allPalettes.map(p => `<option value="${_escape(p.key)}" ${adaptive.episode_palette === p.key ? 'selected' : ''}>${_escape(p.label)}</option>`).join('')}
                  </select>
                </label>
                <div style="display:flex;flex-direction:column;justify-content:flex-end;gap:5px">
                  <label class="mg-row-check">
                    <input type="checkbox" id="mg-ad-ep-lock" ${adaptive.episode_palette_lock ? 'checked' : ''}>
                    <span>Lock Episode Palette</span>
                  </label>
                  <label class="mg-row-check">
                    <input type="checkbox" id="mg-design-vary" ${design.vary !== false ? 'checked' : ''}>
                    <span>Mirror &amp; vary repeated categories</span>
                  </label>
                </div>
              </div>
              <small style="display:block;font-size:10px;letter-spacing:.09em;text-transform:uppercase;color:#8c98aa;margin-bottom:7px">Enabled Motion Categories (${Object.keys(TEMPLATES).length})</small>
              <div class="mg-category-grid">
                ${Object.entries(TEMPLATES).map(([id, name]) => `
                  <label class="mg-row-check">
                    <input type="checkbox" data-mg-category="${id}" ${categories[id] !== false ? 'checked' : ''}>
                    <span>${_escape(name)}</span>
                  </label>`).join('')}
              </div>
            </div>

            <div style="border-top:1px solid #28303d;margin-top:12px;padding-top:10px">
              <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">
                <label class="mg-row-check" style="font-weight:600;color:#e6ebf3">
                  <input type="checkbox" id="mg-sfx-enabled" ${sfx.enabled !== false ? 'checked' : ''}>
                  Synchronised Cinematic SFX Bus
                </label>
                <label class="mg-row-check">
                  <input type="checkbox" id="mg-sfx-speech" ${sfx.speech_aware !== false ? 'checked' : ''}>
                  Speech-aware ducking
                </label>
              </div>
              <div class="mg-control-grid" style="margin-top:8px">
                <label>Global SFX Level (${Number(sfx.global_gain_db ?? -18).toFixed(1)} dB)
                  <input id="mg-sfx-gain" type="range" min="-42" max="0" step="0.5" value="${Number(sfx.global_gain_db ?? -18)}">
                </label>
                <label>Audition Clean SFX Library (${sfxList.length})
                  <div style="display:flex;gap:6px">
                    <select id="mg-sfx-audition-sel">
                      ${sfxList.map(item => `<option value="${_escape(item.file)}">${_escape(item.sfx_id ? (item.event + ' · ' + item.sfx_id) : item.file.replace('.wav', ''))}</option>`).join('')}
                    </select>
                    <button type="button" class="button secondary" id="mg-sfx-audition-btn" style="padding:6px 10px;white-space:nowrap">▶ Play</button>
                  </div>
                </label>
              </div>
            </div>
          </fieldset>

          ${enabled ? `
            <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:8px;padding:6px 10px;background:#111927;border:1px solid #263449;border-radius:6px;font-size:11px;color:#b8c7dd">
              <span>Engine: <b style="color:#eef4ff">${_escape(catMeta.engine || 'storyroom-kit (Casefile Studio v0.4.66)')}</b> · Adaptive Cinematic Styling · Locked Structure &amp; Sync</span>
              ${seqs.length ? `<button type="button" class="button secondary" id="mg-export-plan" style="padding:3px 9px;font-size:10.5px">Export Plan / EDL</button>` : ''}
            </div>
            <div class="mg-actions" style="margin-bottom:12px">
              <button type="button" class="button primary" id="mg-analyse">Analyse Documentary &amp; Generate</button>
              <button type="button" class="button secondary" id="mg-add-manual">+ New Manual Sequence</button>
              ${suggestions.length ? `<button type="button" class="button secondary" id="mg-approve-all">Approve All (${suggestions.length})</button>` : ''}
            </div>
            <div id="mg-analysis-box"></div>
            <div id="mg-recommended-box"></div>
            <h3 class="mg-section-title">Timeline Motion Sequences (${seqs.length})</h3>
            <div id="mg-sequences-box"></div>
          ` : '<div class="mg-status">Motion graphics are currently disabled (original storyboard &amp; audio untouched). Enable above to analyse or curate animations.</div>'}
        </div>

        <div class="mg-preview-panel">
          ${enabled ? `
            <div class="mg-stage-shell">
              <div class="mg-stage">
                <video id="mg-preview-video" controls playsinline preload="metadata"></video>
                <div class="mg-empty" id="mg-preview-empty">Select ▶ Preview on any sequence to render video + synced SFX</div>
              </div>
            </div>
            <div id="mg-inspector-box" style="margin-top:14px"></div>
            <div class="mg-controls" style="margin-top:14px">
              <fieldset>
                <legend>Global Typography Scale</legend>
                <div class="mg-control-grid">
                  <label>Headline Scale (%)
                    <input id="mg-title-scale" type="number" min="65" max="150" value="${Math.round((design.title_scale || 1) * 100)}">
                  </label>
                  <label>Body &amp; Docket Scale (%)
                    <input id="mg-body-scale" type="number" min="65" max="150" value="${Math.round((design.body_scale || 1) * 100)}">
                  </label>
                </div>
                <div class="mg-actions" style="margin-top:10px">
                  <button type="button" class="button secondary" id="mg-save-design">Apply Global Typography</button>
                </div>
              </fieldset>
            </div>
          ` : ''}
        </div>
      </div>`;

    // Bind global controls
    document.getElementById('mg-enabled')?.addEventListener('change', e => _patch({ enabled: e.target.checked }));
    document.getElementById('mg-mode')?.addEventListener('change', e => _patch({ mode: e.target.value }));
    document.getElementById('mg-placement')?.addEventListener('change', e => _patch({ placement: e.target.value }));
    document.getElementById('mg-frequency')?.addEventListener('change', e => _patch({ frequency: e.target.value }));
    document.getElementById('mg-render-res')?.addEventListener('change', e => _patch({ render: { resolution: e.target.value } }));
    const _pushEpisodeAdaptive = () => {
      const ep = document.getElementById('mg-episode-theme')?.value || 'classic';
      const adaptiveNext = {
        color_strategy: document.getElementById('mg-ad-strategy')?.value || 'adaptive',
        variation_intensity: document.getElementById('mg-ad-variation')?.value || 'medium_high',
        icon_mode: document.getElementById('mg-ad-icons')?.value || 'context_aware',
        texture_mode: document.getElementById('mg-ad-textures')?.value || 'adaptive',
        episode_palette: document.getElementById('mg-ad-ep-palette')?.value || '',
        episode_palette_lock: !!document.getElementById('mg-ad-ep-lock')?.checked,
      };
      _stylingAction({ action: 'episode_settings', episode_theme: ep, adaptive: adaptiveNext });
    };
    document.getElementById('mg-episode-theme')?.addEventListener('change', _pushEpisodeAdaptive);
    document.getElementById('mg-ad-strategy')?.addEventListener('change', _pushEpisodeAdaptive);
    document.getElementById('mg-ad-variation')?.addEventListener('change', _pushEpisodeAdaptive);
    document.getElementById('mg-ad-icons')?.addEventListener('change', _pushEpisodeAdaptive);
    document.getElementById('mg-ad-textures')?.addEventListener('change', _pushEpisodeAdaptive);
    document.getElementById('mg-ad-ep-palette')?.addEventListener('change', _pushEpisodeAdaptive);
    document.getElementById('mg-ad-ep-lock')?.addEventListener('change', _pushEpisodeAdaptive);
    document.getElementById('mg-design-vary')?.addEventListener('change', e => {
      _patch({ design: { ...(_state.settings.design || {}), vary: e.target.checked } });
    });
    document.getElementById('mg-styling-shuffle-all')?.addEventListener('click', () => _stylingAction({ action: 'shuffle', apply_scope: 'all' }));
    document.getElementById('mg-styling-undo')?.addEventListener('click', () => _stylingAction({ action: 'undo' }));
    document.getElementById('mg-styling-reset-all')?.addEventListener('click', () => _stylingAction({ action: 'reset_auto', apply_scope: 'all' }));

    body.querySelectorAll('[data-mg-category]').forEach(box => box.addEventListener('change', () => {
      const next = { ...categories };
      body.querySelectorAll('[data-mg-category]').forEach(x => { next[x.dataset.mgCategory] = x.checked; });
      _patch({ categories: next });
    }));

    document.getElementById('mg-sfx-enabled')?.addEventListener('change', _saveSfx);
    document.getElementById('mg-sfx-speech')?.addEventListener('change', _saveSfx);
    document.getElementById('mg-sfx-gain')?.addEventListener('change', _saveSfx);
    document.getElementById('mg-sfx-audition-btn')?.addEventListener('click', () => {
      const sel = document.getElementById('mg-sfx-audition-sel');
      if (sel && sel.value) _playSfxSample(sel.value, -4);
    });

    document.getElementById('mg-analyse')?.addEventListener('click', _analyse);
    document.getElementById('mg-add-manual')?.addEventListener('click', _openManualCreator);
    document.getElementById('mg-approve-all')?.addEventListener('click', _approveAll);
    document.getElementById('mg-save-design')?.addEventListener('click', _saveDesign);
    document.getElementById('mg-export-plan')?.addEventListener('click', async () => {
      try {
        const res = await _fetchJSON(_url('/export-plan'), { method: 'POST', body: '{}' });
        _toast(`Exported storyroom-kit plan.json, placements.csv & timeline.edl (${res.graphics_count || 0} graphics).`);
      } catch (err) {
        _toast('Export failed: ' + (err.message || err));
      }
    });

    if (enabled) {
      _renderAnalysis();
      _renderRecommended(suggestions);
      _renderSequences(seqs);
      _renderInspector();
      if (_selectedId) {
        const found = _findSeq(_selectedId);
        if (found) _previewSequence(_selectedId, true);
      }
    }
  }

  // ---------- Analysis & Cards ----------

  function _renderAnalysis() {
    const box = document.getElementById('mg-analysis-box');
    if (!box) return;
    const analysis = _state.analysis;
    if (!analysis) { box.innerHTML = ''; return; }
    const s = analysis.summary || {};
    const excl = analysis.excluded || [];
    const fails = analysis.qc_failures || [];
    box.innerHTML = `
      <div class="mg-analysis">
        <b>${s.narration_blocks || 0}</b> SRT cues ·
        <b>${s.windows || s.narration_blocks || 0}</b> soundbite-safe narration windows ·
        <b>${s.candidates || 0}</b> analytical candidates ·
        <b>${s.excluded || 0}</b> sensitive/CTA excluded ·
        <b>${s.recommended || 0}</b> verified recommendations
        ${(excl.length || fails.length) ? `
          <details style="margin-top:6px">
            <summary style="cursor:pointer;color:#8fa2bd">Editorial &amp; QC log (${excl.length + fails.length})</summary>
            <div style="margin-top:5px;max-height:110px;overflow:auto;font-size:10.5px">
              ${excl.slice(0, 8).map(e => `<div>• Excluded [${_formatTime((e.start_ms || 0) / 1000)}]: ${_escape(e.reason)}</div>`).join('')}
              ${fails.slice(0, 8).map(f => `<div>• Filtered (${_escape(f.template)}): ${_escape((f.qc_reasons || []).join('; '))}</div>`).join('')}
            </div>
          </details>` : ''}
      </div>`;
  }

  function _renderSwatchStrip(colors) {
    if (!colors || typeof colors !== 'object') return '';
    const roles = ['bg', 'accent', 'accent2', 'ink', 'border'];
    const dots = roles.map(r => colors[r]).filter(Boolean)
      .map(hex => `<span class="mg-swatch-dot" style="background:${_escape(hex)}" title="${_escape(hex)}"></span>`).join('');
    return dots ? `<span class="mg-swatch-strip">${dots}</span>` : '';
  }

  function _renderMetadataBadges(seq) {
    const cues = (seq.source_references?.srt_cues || seq.narration_binding || []).filter(Boolean);
    const cueStr = cues.length ? (cues.length === 1 ? `SRT #${cues[0]}` : `SRT #${cues[0]}–#${cues[cues.length - 1]}`) : 'Manual cue';
    const srcs = (seq.source_references?.source_ids || []).filter(Boolean);
    const srcStr = srcs.length ? `Sources: ${srcs.join(', ')}` : 'Narrator VO';
    const confPct = Math.round(Number(seq.confidence ?? 0.85) * 100);
    const hasPhoto = seq.selected_assets?.has_photo || !!(seq.content?.photo_path) || Object.keys(seq.photos || {}).length > 0;
    const assetBadge = hasPhoto
      ? `<span class="mg-meta-chip ok">Photo verified</span>`
      : `<span class="mg-meta-chip">Typographic layout</span>`;
    const reviewBadge = seq.needs_review
      ? `<span class="mg-meta-chip warn" title="${_escape((seq.review_reasons || []).join(' '))}">⚠ Review suggested</span>`
      : '';
    const sfxCount = (seq.sfx_events || []).filter(e => e.enabled !== false).length;
    const st = seq.styling || {};
    const stCols = st.colors || seq.style?.colors || null;
    const palChip = st.palette_label
      ? `<span class="mg-meta-chip" title="${_escape(st.rationale || '')}">${_renderSwatchStrip(stCols)} ${_escape(st.palette_label)}</span>`
      : (stCols ? `<span class="mg-meta-chip">${_renderSwatchStrip(stCols)}</span>` : '');
    const iconChip = st.icon && st.icon !== 'none'
      ? `<span class="mg-meta-chip">✦ ${_escape(st.icon_label || st.icon)}</span>`
      : '';
    const lockChip = st.locked
      ? `<span class="mg-meta-chip locked">🔒 Palette Locked</span>`
      : '';
    return `
      <div class="mg-meta-row">
        ${palChip}
        ${iconChip}
        ${lockChip}
        <span class="mg-meta-chip">${_escape(cueStr)}</span>
        <span class="mg-meta-chip">${_escape(srcStr)}</span>
        <span class="mg-meta-chip">${_escape(seq.placement || 'full_screen')}${seq.placement === 'overlay' && seq.anchor ? ' · ' + _escape(seq.anchor) : ''}</span>
        <span class="mg-meta-chip">${confPct}% confidence</span>
        ${assetBadge}
        <span class="mg-meta-chip">${seq.sfx_enabled === false ? 'SFX muted' : sfxCount + ' SFX cues'}</span>
        ${reviewBadge}
      </div>`;
  }

  function _renderContentSummary(seq) {
    const c = seq.content || {};
    const t = seq.template;
    if (t === 'investigative_findings') {
      const items = (c.findings || []).map(f => typeof f === 'object' ? `${f.title} [${f.status || 'DOCUMENTED'}]` : String(f));
      return items.map(x => `<div class="mg-rec-finding">• ${_escape(x)}</div>`).join('')
        + (c.quote ? `<div class="mg-rec-finding" style="font-style:italic;color:#e5c27a">“${_escape(c.quote)}”</div>` : '');
    }
    if (t === 'chronological_timeline') {
      return (c.events || []).map(e => `<div class="mg-rec-event"><b>${_escape(e.date || '')}</b> — ${_escape(e.event || '')}</div>`).join('');
    }
    if (t === 'conflicting_accounts') {
      return `
        <div class="mg-rec-verified"><b>${_escape(c.first_speaker || c.verified_label || 'Account A')}:</b> ${_escape(c.first_account || c.verified || '')}</div>
        <div class="mg-rec-conflicting"><b>${_escape(c.second_speaker || c.conflicting_label || 'Account B')}:</b> ${_escape(c.second_account || c.conflicting || '')}</div>`;
    }
    if (t === 'legal_proceedings') {
      return `
        <div><b>${_escape(c.court || '')}</b> · ${_escape(c.proceeding || '')}</div>
        ${(c.charges || []).map((ch, i) => `<div class="mg-rec-charge">${i + 1}. ${_escape(ch)}</div>`).join('')}
        ${c.stamp ? `<div class="mg-rec-verdict"><b>Status Stamp:</b> ${_escape(c.stamp)} ${_escape(c.stamp_sub || '')}</div>` : ''}`;
    }
    if (t === 'evidence_analysis') {
      const evs = (c.evidence || []).map(e => `<div class="mg-rec-finding"><b>${_escape(e.code || 'E')} ${_escape(e.title || '')}:</b> ${_escape(e.description || e.text || '')} <small>[${_escape(e.status || '')}]</small></div>`).join('');
      const cns = (c.connections || []).length ? `<div style="margin-top:4px;color:#66d7cb">Route: ${(c.connections || []).map(n => _escape(n.title || '')).join(' → ')}</div>` : '';
      return evs + cns;
    }
    if (t === 'case_turning_point') {
      return `<div><small>${_escape(c.question || '')}</small> → <b>${_escape(c.pivot_date || '')}: ${_escape(c.headline || '')}</b> [${_escape(c.status || '')}]</div>`;
    }
    if (t === 'person_dossier') {
      return `<div><b>${_escape(c.subject || c.person_name || '')}</b> · ${_escape(c.subtitle || '')}</div>`
        + (c.rows || []).map(r => `<div class="mg-rec-finding">• <b>${_escape(r.label || '')}:</b> ${_escape(r.value || '')}</div>`).join('');
    }
    if (t === 'audio_transcript') {
      return `<div><b>${_escape(c.speaker || '')}</b> (${_escape(c.timestamp || '')})</div><div style="font-style:italic;color:#ffd27d">“${_escape(c.quote || '')}”</div>`;
    }
    if (t === 'message_thread') {
      return (c.messages || []).map(m => `<div class="mg-rec-finding"><b>${_escape(m.sender || '')} [${_escape(m.time || '')}]:</b> ${_escape(m.body || '')}</div>`).join('')
        + (c.alert ? `<div class="mg-rec-conflicting"><b>Alert:</b> ${_escape(c.alert)}</div>` : '');
    }
    if (t === 'location_distance') {
      return `<div><b>${_escape(c.corridor || '')}</b> · ${Number(c.miles || 0).toFixed(1)} MI / ${Number(c.minutes || 0)} MIN</div>`
        + `<div style="color:#e8b04b">${(c.stops || []).map(s => _escape(s.title || '')).join(' → ')}</div>`;
    }
    if (t === 'financial_trail') {
      return `<div><b>${_escape(c.headline || '')}</b> · Total $${Number(c.total_value || 0).toLocaleString()}</div>`
        + (c.nodes || []).map(n => `<div class="mg-rec-finding">• <b>${_escape(n.date || '')}:</b> ${_escape(n.title || '')} (${_escape(n.amount || '')})</div>`).join('');
    }
    return '';
  }

  function _renderRecommended(suggestions) {
    const box = document.getElementById('mg-recommended-box');
    if (!box) return;
    if (!suggestions.length) {
      box.innerHTML = `
        <h3 class="mg-section-title">Recommended Sequences (0)</h3>
        <div class="mg-status">Click <b>Analyse Documentary &amp; Generate</b> to detect high-value analytical passages across your script, SRT, People, and timeline.</div>`;
      return;
    }
    box.innerHTML = `
      <h3 class="mg-section-title">Recommended Sequences (${suggestions.length})</h3>
      ${suggestions.map(sug => {
        const dur = (sug.end_s - sug.start_s).toFixed(2);
        const title = sug.content?.title || sug.content?.court || sug.content?.headline || TEMPLATES[sug.template];
        return `
          <div class="mg-recommendation ${_selectedId === sug.id ? 'active' : ''}" data-id="${sug.id}">
            <div class="mg-rec-header">
              <span class="mg-rec-template">${_escape(TEMPLATES[sug.template] || sug.template)}</span>
              <span class="mg-rec-time">IN ${_formatTimePrecise(sug.start_s)} → OUT ${_formatTimePrecise(sug.end_s)} (${dur}s)</span>
            </div>
            ${_renderMetadataBadges(sug)}
            <div class="mg-rec-heading"><b>${_escape(title)}</b></div>
            <div class="mg-rec-body">${_renderContentSummary(sug)}</div>
            <div class="mg-rec-reason"><small>Editorial rationale</small><p>${_escape(sug.editorial_reason || sug.reason || '')}</p></div>
            ${(sug.review_reasons || []).length ? `<div class="mg-status warn" style="margin:6px 0">${_escape(sug.review_reasons.join(' · '))}</div>` : ''}
            <div class="mg-rec-actions">
              <button type="button" data-act="preview" data-id="${sug.id}">▶ Preview</button>
              <button type="button" class="primary" data-act="accept" data-id="${sug.id}">✓ Approve</button>
              <button type="button" data-act="edit" data-id="${sug.id}">✎ Style &amp; Edit</button>
              <button type="button" data-act="shuffle" data-id="${sug.id}">↻ Shuffle Palette</button>
              <button type="button" data-act="regenerate" data-id="${sug.id}">↻ Regenerate</button>
              <button type="button" class="danger" data-act="reject" data-id="${sug.id}">✗ Reject</button>
            </div>
          </div>`;
      }).join('')}`;

    box.querySelectorAll('button[data-act]').forEach(btn => {
      btn.addEventListener('click', () => _handleCardAction('suggestions', btn.dataset.act, btn.dataset.id));
    });
  }

  function _renderSequences(seqs) {
    const box = document.getElementById('mg-sequences-box');
    if (!box) return;
    if (!seqs.length) {
      box.innerHTML = '<div class="mg-status">No approved sequences on the timeline yet.</div>';
      return;
    }
    box.innerHTML = seqs.map((seq, idx) => {
      const dur = (seq.end_s - seq.start_s).toFixed(2);
      const title = seq.content?.title || seq.content?.court || seq.content?.headline || TEMPLATES[seq.template];
      const isEn = seq.enabled !== false;
      return `
        <div class="mg-sequence ${_selectedId === seq.id ? 'active' : ''}" data-id="${seq.id}" style="${isEn ? '' : 'opacity:.62'}">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:4px">
            <small>MG${String(idx + 1).padStart(2, '0')} · ${_escape(TEMPLATES[seq.template] || seq.template)} · ${_formatTimePrecise(seq.start_s)} – ${_formatTimePrecise(seq.end_s)} (${dur}s)</small>
            <label class="mg-row-check" style="font-size:10.5px">
              <input type="checkbox" data-seq-toggle="${seq.id}" ${isEn ? 'checked' : ''}> Active
            </label>
          </div>
          <h4>${_escape(title)}</h4>
          ${_renderMetadataBadges(seq)}
          <div class="mg-rec-body" style="margin-top:6px">${_renderContentSummary(seq)}</div>
          <div class="mg-seq-actions">
            <button type="button" data-act="preview" data-id="${seq.id}">▶ Preview</button>
            <button type="button" data-act="edit" data-id="${seq.id}">✎ Style &amp; Timing</button>
            <button type="button" data-act="shuffle" data-id="${seq.id}">↻ Shuffle Palette</button>
            <button type="button" data-act="seek" data-id="${seq.id}">⌖ Jump Timeline</button>
            <button type="button" data-act="regenerate" data-id="${seq.id}">↻ Regenerate</button>
            <button type="button" class="danger" data-act="remove" data-id="${seq.id}">Remove</button>
          </div>
        </div>`;
    }).join('');

    box.querySelectorAll('button[data-act]').forEach(btn => {
      btn.addEventListener('click', () => _handleCardAction('sequences', btn.dataset.act, btn.dataset.id));
    });
    box.querySelectorAll('[data-seq-toggle]').forEach(chk => {
      chk.addEventListener('change', () => {
        const next = (_state.settings.sequences || []).map(s => s.id === chk.dataset.seqToggle ? { ...s, enabled: chk.checked } : s);
        _patch({ sequences: next });
      });
    });
  }

  // ---------- Structured Studio Inspector ----------

  function _renderInspector() {
    const box = document.getElementById('mg-inspector-box');
    if (!box) return;
    if (!_editingTarget) {
      box.innerHTML = '';
      return;
    }
    const found = _findSeq(_editingTarget.id);
    if (!found) {
      _editingTarget = null;
      box.innerHTML = '';
      return;
    }
    const seq = found.seq;
    const listKey = found.listKey;
    const c = seq.content || {};
    const photoChoices = (_state.catalogue?.photo_choices) || [];
    const sfxCat = (_state.catalogue?.sfx_catalogue) || [];
    const elTimings = (seq.reveal_timings?.elements) || [];
    const customTimings = seq.element_timings || {};
    const sfxEvents = seq.sfx_events || [];

    box.innerHTML = `
      <fieldset class="mg-controls mg-inspector-panel">
        <legend>Sequence Studio Inspector — ${_escape(TEMPLATES[seq.template] || seq.template)}</legend>

        <div class="mg-control-grid">
          <label>Category Template
            <select id="mgi-template">
              ${Object.entries(TEMPLATES).map(([k, v]) => `<option value="${k}" ${seq.template === k ? 'selected' : ''}>${_escape(v)}</option>`).join('')}
            </select>
          </label>
          <label>Placement
            <select id="mgi-placement">
              <option value="full_screen" ${seq.placement !== 'overlay' ? 'selected' : ''}>Full-screen composition</option>
              <option value="overlay" ${seq.placement === 'overlay' ? 'selected' : ''}>Contextual overlay card</option>
            </select>
          </label>
        </div>

        <div class="mg-control-grid" style="margin-top:8px">
          <label>Timeline IN (s)
            <input id="mgi-start" type="number" step="0.05" min="0" value="${Number(seq.start_s).toFixed(2)}">
          </label>
          <label>Timeline OUT (s)
            <input id="mgi-end" type="number" step="0.05" min="0.5" value="${Number(seq.end_s).toFixed(2)}">
          </label>
        </div>

        <div class="mg-control-grid" style="margin-top:8px">
          <label>Overlay Anchor Quadrant
            <select id="mgi-anchor">
              ${['lower-left', 'lower-right', 'upper-left', 'upper-right'].map(a => `<option value="${a}" ${(seq.anchor || 'lower-left') === a ? 'selected' : ''}>${a}</option>`).join('')}
            </select>
          </label>
          <label>Verified Photo / Portrait Asset
            <select id="mgi-asset">
              <option value="" ${!seq.asset_ref ? 'selected' : ''}>Automatic verified match</option>
              <option value="none" ${seq.asset_ref === 'none' ? 'selected' : ''}>No photo (clean typographic plate)</option>
              ${photoChoices.map(ch => `<option value="${_escape(ch.id)}" ${seq.asset_ref === ch.id ? 'selected' : ''}>${_escape(ch.label)}</option>`).join('')}
            </select>
          </label>
        </div>

        <div class="mg-control-grid" style="margin-top:8px;grid-template-columns:1fr 1fr 1fr">
          <label>Pos X (%)
            <input id="mgi-ox" type="number" min="-40" max="40" step="1" value="${Math.round((seq.offset_x || 0) * 100)}">
          </label>
          <label>Pos Y (%)
            <input id="mgi-oy" type="number" min="-40" max="40" step="1" value="${Math.round((seq.offset_y || 0) * 100)}">
          </label>
          <label>Size (%)
            <input id="mgi-scale" type="number" min="55" max="145" step="5" value="${Math.round((seq.scale || 1) * 100)}">
          </label>
        </div>

        ${(() => {
          const kitInfo = ((_state.catalogue?.kit_catalog?.by_editor) || {})[seq.template] || {};
          const pals = kitInfo.palettes || [];
          const fonts = kitInfo.fonts || ['design'];
          const curLook = seq.look || {};
          const styleNotes = (seq.style?.notes || []).filter(Boolean);
          const adaptiveCat = (_state.catalogue?.adaptive_catalog) || {};
          const allPals = adaptiveCat.palettes || [];
          const allIcons = adaptiveCat.icons || [];
          const allTextures = adaptiveCat.textures || [];
          const allTreatments = adaptiveCat.photo_treatments || [];
          const st = seq.styling || {};
          const stCols = Object.assign({
            bg: '#10141B', bg2: '#171D27', accent: '#DC5E66', accent2: '#E4AC52',
            ink: '#F2F0EC', muted: '#ABB4C2', border: '#384354', line: '#7A8BA3',
          }, seq.style?.colors || {}, st.colors || {});
          const undoAvail = !!(_state.catalogue?.undo_available || (_state.settings?.styling_undo_stack || []).length);
          const colorRoles = [
            ['bg', 'Background'],
            ['bg2', 'Card / Surface'],
            ['accent', 'Primary Accent'],
            ['accent2', 'Secondary Accent'],
            ['ink', 'Primary Text'],
            ['muted', 'Muted Label Text'],
            ['border', 'Card / Frame Border'],
            ['line', 'Connecting Line'],
          ];
          return `
            <details style="border-top:1px solid #28303d;margin-top:10px;padding-top:8px" open>
              <summary style="cursor:pointer;font-size:10.5px;text-transform:uppercase;letter-spacing:.09em;color:#9eb8de;font-weight:700">Adaptive &amp; Manual Cinematic Styling (Structure &amp; Sync Locked)</summary>
              <div style="margin-top:8px">
                <div class="mg-style-context">
                  <div><b>Active Mode:</b> ${_escape((st.mode || 'auto').toUpperCase())}${st.locked ? ' · <span style="color:#ffd166">🔒 LOCKED</span>' : ''} · ${_renderSwatchStrip(stCols)} <b>${_escape(st.palette_label || 'Classic Casefile')}</b></div>
                  ${st.rationale ? `<div style="margin-top:2px;color:#8fa4c2">${_escape(st.rationale)}</div>` : ''}
                </div>
                <div class="mg-control-grid" style="grid-template-columns:1.4fr auto auto;align-items:end">
                  <label>Individual Animation Palette
                    <select id="mgi-st-palette">
                      <option value="">Custom / Current HEX Roles</option>
                      ${allPals.map(p => `<option value="${_escape(p.key)}" ${st.palette === p.key ? 'selected' : ''}>${_escape(p.label)}${p.is_light ? ' (Light)' : ''}</option>`).join('')}
                    </select>
                  </label>
                  <button type="button" class="button secondary" id="mgi-st-shuffle" style="padding:6px 10px;font-size:10.5px;white-space:nowrap" title="Cycle context-suitable palettes without altering timing">↻ Shuffle Suitable</button>
                  <label class="mg-row-check" style="padding-bottom:6px;white-space:nowrap">
                    <input type="checkbox" id="mgi-st-locked" ${st.locked ? 'checked' : ''}>
                    <span>🔒 Lock Palette</span>
                  </label>
                </div>

                <div class="mg-color-grid">
                  ${colorRoles.map(([role, label]) => {
                    const hex = (/^#[0-9A-Fa-f]{6}$/.test(stCols[role] || '') ? stCols[role] : '#10141B').toUpperCase();
                    return `
                      <div class="mg-color-field">
                        <span>${_escape(label)}</span>
                        <div class="mg-color-pair">
                          <input type="color" data-st-picker="${role}" value="${hex}">
                          <input type="text" data-st-hex="${role}" maxlength="7" value="${hex}" spellcheck="false">
                        </div>
                      </div>`;
                  }).join('')}
                </div>

                <div class="mg-control-grid" style="margin-top:8px;grid-template-columns:1fr 1fr 1fr">
                  <label>Contextual Vector Icon
                    <select id="mgi-st-icon">
                      ${allIcons.map(ic => `<option value="${_escape(ic.key)}" ${(st.icon || 'none') === ic.key ? 'selected' : ''}>${_escape(ic.label)}</option>`).join('')}
                    </select>
                  </label>
                  <label>Background Texture
                    <select id="mgi-st-texture">
                      ${allTextures.map(tx => `<option value="${_escape(tx.key)}" ${(st.texture || 'clean') === tx.key ? 'selected' : ''}>${_escape(tx.label)}</option>`).join('')}
                    </select>
                  </label>
                  <label>Photo Grade
                    <select id="mgi-st-photo">
                      ${allTreatments.map(pt => `<option value="${_escape(pt.key)}" ${(st.photo_treatment || 'natural') === pt.key ? 'selected' : ''}>${_escape(pt.label)}</option>`).join('')}
                    </select>
                  </label>
                </div>

                <div class="mg-control-grid" style="margin-top:8px;grid-template-columns:1fr 1fr 1fr">
                  <label>Typography Style
                    <select id="mgi-kit-font">
                      ${fonts.map(f => `<option value="${_escape(f)}" ${(curLook.font || 'design') === f ? 'selected' : ''}>${_escape(f)}</option>`).join('')}
                    </select>
                  </label>
                  <label>Casefile Base Set
                    <select id="mgi-kit-palette">
                      <option value="" ${!curLook.palette ? 'selected' : ''}>Default (A)</option>
                      ${pals.map(p => `<option value="${_escape(p.key)}" ${curLook.palette === p.key ? 'selected' : ''}>${_escape(p.key + ' · ' + p.label)}</option>`).join('')}
                    </select>
                  </label>
                  <label>Footage Dim
                    <input id="mgi-kit-dim" type="number" min="0.25" max="0.90" step="0.05" value="${Number(curLook.dim ?? kitInfo.dim ?? 0.62).toFixed(2)}">
                  </label>
                </div>
                ${kitInfo.mirror ? `<label class="mg-row-check" style="margin-top:6px"><input type="checkbox" id="mgi-kit-mirror" ${curLook.mirror ? 'checked' : ''}> Mirror portrait / docket side</label>` : ''}
                ${styleNotes.length ? `<div style="margin-top:6px;font-size:10.5px;color:#e6b85c">${styleNotes.map(n => '• ' + _escape(n)).join('<br>')}</div>` : ''}

                <div class="mg-style-actions">
                  <button type="button" class="primary" id="mgi-st-apply-one">Apply to This Animation</button>
                  <button type="button" id="mgi-st-apply-all" title="Apply these colours/texture/grade across all unlocked animations">Apply to Entire Documentary</button>
                  <button type="button" id="mgi-st-reset-one">Reset to Auto Styling</button>
                  <button type="button" id="mgi-st-undo" ${undoAvail ? '' : 'disabled'}>↶ Undo Styling</button>
                </div>
              </div>
            </details>`;
        })()}

        <div style="border-top:1px solid #28303d;margin-top:10px;padding-top:10px">
          <small style="display:block;font-size:10px;text-transform:uppercase;letter-spacing:.09em;color:#8fa2bd;margin-bottom:6px">Editable On-Screen Text</small>
          ${_renderCategoryFields(seq.template, c)}
        </div>

        ${elTimings.length ? `
        <details style="border-top:1px solid #28303d;margin-top:10px;padding-top:8px">
          <summary style="cursor:pointer;font-size:10.5px;text-transform:uppercase;letter-spacing:.08em;color:#9eb0c7">Element Reveal Timings (${elTimings.length} word-synced cues)</summary>
          <div class="mg-control-grid" style="margin-top:8px">
            ${elTimings.map(el => {
              const curVal = customTimings[el.id] !== undefined ? customTimings[el.id] : el.at_s;
              return `<label>${_escape(el.label || el.id)} (s from IN)
                <input type="number" step="0.05" min="0" data-el-timing="${_escape(el.id)}" value="${Number(curVal).toFixed(2)}">
              </label>`;
            }).join('')}
          </div>
        </details>` : ''}

        <details style="border-top:1px solid #28303d;margin-top:10px;padding-top:8px" open>
          <summary style="cursor:pointer;font-size:10.5px;text-transform:uppercase;letter-spacing:.08em;color:#9eb0c7">Synchronised SFX Events (${sfxEvents.length})</summary>
          <div style="display:flex;align-items:center;gap:12px;margin-top:8px">
            <label class="mg-row-check">
              <input type="checkbox" id="mgi-sfx-en" ${seq.sfx_enabled !== false ? 'checked' : ''}> Sequence SFX Active
            </label>
            <label style="flex:1;flex-direction:row;align-items:center;gap:6px">Trim (dB)
              <input id="mgi-sfx-db" type="number" min="-24" max="12" step="0.5" value="${Number(seq.sfx_gain_db || 0)}" style="width:74px">
            </label>
          </div>
          <div id="mgi-sfx-rows" style="margin-top:8px;display:flex;flex-direction:column;gap:6px">
            ${sfxEvents.map((ev, idx) => `
              <div class="mg-sfx-row" data-sfx-idx="${idx}">
                <input type="checkbox" class="mgi-ev-en" ${ev.enabled !== false ? 'checked' : ''} title="Enable this SFX">
                <input type="number" class="mgi-ev-at" step="0.02" min="0" value="${Number(ev.keyframe_s ?? ev.at_s ?? 0).toFixed(2)}" style="width:64px" title="Visual keyframe time (s)">
                <select class="mgi-ev-file" style="flex:1">
                  ${sfxCat.map(sc => `<option value="${_escape(sc.file)}" ${ev.file === sc.file ? 'selected' : ''}>${_escape(sc.sfx_id ? (sc.event + ' · ' + sc.sfx_id) : sc.file.replace('.wav', ''))}</option>`).join('')}
                </select>
                <input type="number" class="mgi-ev-db" step="1" min="-30" max="6" value="${Number(ev.gain_db ?? 0)}" style="width:58px" title="Event gain trim (dB)">
                <button type="button" class="mgi-ev-play" title="Audition WAV">▶</button>
                <button type="button" class="mgi-ev-del" title="Remove SFX">×</button>
              </div>`).join('')}
          </div>
          <button type="button" class="button secondary" id="mgi-sfx-add" style="margin-top:6px;padding:4px 10px;font-size:10px">+ Add SFX Cue</button>
        </details>

        <div class="mg-actions" style="margin-top:12px">
          <button type="button" class="button secondary" id="mgi-close">Close Inspector</button>
          <button type="button" class="button primary" id="mgi-save">Save &amp; Render Preview</button>
        </div>
      </fieldset>`;

    box.querySelectorAll('.mgi-ev-play').forEach(btn => {
      btn.addEventListener('click', e => {
        const row = e.target.closest('.mg-sfx-row');
        const file = row?.querySelector('.mgi-ev-file')?.value;
        _playSfxSample(file, -4);
      });
    });
    box.querySelectorAll('.mgi-ev-del').forEach(btn => {
      btn.addEventListener('click', e => e.target.closest('.mg-sfx-row')?.remove());
    });
    document.getElementById('mgi-sfx-add')?.addEventListener('click', () => {
      const wrap = document.getElementById('mgi-sfx-rows');
      if (!wrap || !sfxCat.length) return;
      const div = document.createElement('div');
      div.className = 'mg-sfx-row';
      div.innerHTML = `
        <input type="checkbox" class="mgi-ev-en" checked>
        <input type="number" class="mgi-ev-at" step="0.02" min="0" value="0.50" style="width:64px">
        <select class="mgi-ev-file" style="flex:1">${sfxCat.map(sc => `<option value="${_escape(sc.file)}">${_escape(sc.sfx_id ? (sc.event + ' · ' + sc.sfx_id) : sc.file.replace('.wav', ''))}</option>`).join('')}</select>
        <input type="number" class="mgi-ev-db" step="1" min="-30" max="6" value="0" style="width:58px">
        <button type="button" class="mgi-ev-play">▶</button>
        <button type="button" class="mgi-ev-del">×</button>`;
      div.querySelector('.mgi-ev-play').addEventListener('click', () => _playSfxSample(div.querySelector('.mgi-ev-file').value, -4));
      div.querySelector('.mgi-ev-del').addEventListener('click', () => div.remove());
      wrap.appendChild(div);
    });

    // Bind Adaptive & Manual Styling controls inside Inspector
    const palMap = {};
    ((_state.catalogue?.adaptive_catalog?.palettes) || []).forEach(p => { palMap[p.key] = p; });
    box.querySelectorAll('[data-st-picker]').forEach(picker => {
      picker.addEventListener('input', () => {
        const role = picker.dataset.stPicker;
        const hexInp = box.querySelector(`[data-st-hex="${role}"]`);
        if (hexInp) hexInp.value = picker.value.toUpperCase();
        const palSel = document.getElementById('mgi-st-palette');
        if (palSel) palSel.value = '';
      });
    });
    box.querySelectorAll('[data-st-hex]').forEach(hexInp => {
      hexInp.addEventListener('input', () => {
        const role = hexInp.dataset.stHex;
        let v = hexInp.value.trim().toUpperCase();
        if (v && !v.startsWith('#')) v = '#' + v;
        if (/^#[0-9A-F]{6}$/.test(v)) {
          const picker = box.querySelector(`[data-st-picker="${role}"]`);
          if (picker) picker.value = v;
          const palSel = document.getElementById('mgi-st-palette');
          if (palSel) palSel.value = '';
        }
      });
    });
    document.getElementById('mgi-st-palette')?.addEventListener('change', e => {
      const pObj = palMap[e.target.value];
      if (pObj && pObj.colors) {
        Object.entries(pObj.colors).forEach(([role, hex]) => {
          const h = String(hex).toUpperCase();
          const picker = box.querySelector(`[data-st-picker="${role}"]`);
          const hexInp = box.querySelector(`[data-st-hex="${role}"]`);
          if (picker) picker.value = h;
          if (hexInp) hexInp.value = h;
        });
      }
    });
    const _collectInspectorStylingPatch = () => {
      const colors = {};
      box.querySelectorAll('[data-st-hex]').forEach(inp => {
        let v = inp.value.trim().toUpperCase();
        if (v && !v.startsWith('#')) v = '#' + v;
        if (/^#[0-9A-F]{6}$/.test(v)) colors[inp.dataset.stHex] = v;
      });
      const patchObj = {
        colors,
        icon: document.getElementById('mgi-st-icon')?.value || 'none',
        texture: document.getElementById('mgi-st-texture')?.value || 'clean',
        photo_treatment: document.getElementById('mgi-st-photo')?.value || 'natural',
        locked: !!document.getElementById('mgi-st-locked')?.checked,
      };
      const selPal = document.getElementById('mgi-st-palette')?.value || '';
      if (selPal) patchObj.palette = selPal;
      return patchObj;
    };
    document.getElementById('mgi-st-shuffle')?.addEventListener('click', () => {
      _selectedId = seq.id;
      _stylingAction({ action: 'shuffle', id: seq.id, apply_scope: 'one' }, seq.id);
    });
    document.getElementById('mgi-st-locked')?.addEventListener('change', e => {
      _selectedId = seq.id;
      _stylingAction({ action: 'sequence_override', id: seq.id, apply_scope: 'one', patch: { locked: !!e.target.checked } }, seq.id);
    });
    document.getElementById('mgi-st-apply-one')?.addEventListener('click', () => {
      _selectedId = seq.id;
      _stylingAction({ action: 'sequence_override', id: seq.id, apply_scope: 'one', patch: _collectInspectorStylingPatch() }, seq.id);
    });
    document.getElementById('mgi-st-apply-all')?.addEventListener('click', () => {
      _selectedId = seq.id;
      _stylingAction({ action: 'sequence_override', id: seq.id, apply_scope: 'all', patch: _collectInspectorStylingPatch() }, seq.id);
    });
    document.getElementById('mgi-st-reset-one')?.addEventListener('click', () => {
      _selectedId = seq.id;
      _stylingAction({ action: 'reset_auto', id: seq.id, apply_scope: 'one' }, seq.id);
    });
    document.getElementById('mgi-st-undo')?.addEventListener('click', () => {
      _selectedId = seq.id;
      _stylingAction({ action: 'undo', id: seq.id }, seq.id);
    });

    document.getElementById('mgi-close')?.addEventListener('click', () => { _editingTarget = null; _renderInspector(); });
    document.getElementById('mgi-save')?.addEventListener('click', () => _saveInspector(seq, listKey));
  }

  function _renderCategoryFields(template, c) {
    if (template === 'investigative_findings') {
      const lines = (c.findings || []).map(f => typeof f === 'object' ? `${f.title || ''} | ${f.subline || ''} | ${f.status || 'DOCUMENTED'}` : `${f} | | DOCUMENTED`).join('\n');
      return `
        <div class="mg-control-grid">
          <label>Chapter Kicker<input id="mgi-c-kicker" type="text" value="${_escape(c.kicker || '')}"></label>
          <label>Main Headline<input id="mgi-c-title" type="text" value="${_escape(c.title || '')}"></label>
        </div>
        <div class="mg-control-grid" style="margin-top:6px">
          <label>Subject / Speaker Name<input id="mgi-c-person" type="text" value="${_escape(c.person_name || '')}"></label>
          <label>Role / Designation<input id="mgi-c-role" type="text" value="${_escape(c.person_role || '')}"></label>
        </div>
        <label style="margin-top:6px">Briefing Subkicker<input id="mgi-c-subkicker" type="text" value="${_escape(c.subkicker || '')}"></label>
        <label style="margin-top:6px">Findings (one per line: Title | Subline | Status)<textarea id="mgi-c-lines" rows="4">${_escape(lines)}</textarea></label>
        <div class="mg-control-grid" style="margin-top:6px">
          <label>Attributed Quote<input id="mgi-c-quote" type="text" value="${_escape(c.quote || '')}"></label>
          <label>Quote Source<input id="mgi-c-qattr" type="text" value="${_escape(c.quote_attribution || '')}"></label>
        </div>`;
    }
    if (template === 'chronological_timeline') {
      const lines = (c.events || []).map(e => `${e.date || ''} | ${e.event || ''} | ${e.detail || ''}`).join('\n');
      return `
        <div class="mg-control-grid">
          <label>Chapter Kicker<input id="mgi-c-kicker" type="text" value="${_escape(c.kicker || '')}"></label>
          <label>Date Span<input id="mgi-c-span" type="text" value="${_escape(c.date_span || '')}"></label>
        </div>
        <label style="margin-top:6px">Timeline Title<input id="mgi-c-title" type="text" value="${_escape(c.title || '')}"></label>
        <label style="margin-top:6px">Dated Events (one per line: Date | Event | Detail)<textarea id="mgi-c-lines" rows="4">${_escape(lines)}</textarea></label>`;
    }
    if (template === 'conflicting_accounts') {
      return `
        <div class="mg-control-grid">
          <label>Left Panel Header<input id="mgi-c-lhdr" type="text" value="${_escape(c.verified_label || '')}"></label>
          <label>Right Panel Header<input id="mgi-c-rhdr" type="text" value="${_escape(c.conflicting_label || '')}"></label>
        </div>
        <label style="margin-top:6px">Left Account Statement<textarea id="mgi-c-left" rows="2">${_escape(c.first_account || c.verified || '')}</textarea></label>
        <label style="margin-top:6px">Left Verbatim Quote (optional)<input id="mgi-c-quote" type="text" value="${_escape(c.first_quote || '')}"></label>
        <label style="margin-top:6px">Right Contrasting Statement<textarea id="mgi-c-right" rows="2">${_escape(c.second_account || c.conflicting || '')}</textarea></label>
        <label style="margin-top:6px">Highlighted Contradiction Words (comma-separated)<input id="mgi-c-hl" type="text" value="${_escape((c.highlights || []).join(', '))}"></label>`;
    }
    if (template === 'legal_proceedings') {
      const charges = (c.charges || []).join('\n');
      return `
        <div class="mg-control-grid">
          <label>Court Header<input id="mgi-c-court" type="text" value="${_escape(c.court || '')}"></label>
          <label>Proceeding &amp; Date<input id="mgi-c-proc" type="text" value="${_escape(c.proceeding || '')}"></label>
        </div>
        <div class="mg-control-grid" style="margin-top:6px">
          <label>Defendant<input id="mgi-c-def" type="text" value="${_escape(c.defendant || '')}"></label>
          <label>Judge / Presiding<input id="mgi-c-judge" type="text" value="${_escape(c.judge || '')}"></label>
        </div>
        <label style="margin-top:6px">Charges / Filings (one per line)<textarea id="mgi-c-lines" rows="3">${_escape(charges)}</textarea></label>
        <div class="mg-control-grid" style="margin-top:6px">
          <label>Status Stamp Main<input id="mgi-c-stamp" type="text" value="${_escape(c.stamp || '')}"></label>
          <label>Status Stamp Subline<input id="mgi-c-stampsub" type="text" value="${_escape(c.stamp_sub || '')}"></label>
        </div>`;
    }
    if (template === 'evidence_analysis') {
      const evLines = (c.evidence || []).map((e, i) => `${e.code || ('E0' + (i + 1))} | ${e.title || ''} | ${e.description || e.text || ''} | ${e.status || 'DOCUMENTED'}`).join('\n');
      const cnLines = (c.connections || []).map(n => `${n.title || ''} | ${n.detail || ''}`).join('\n');
      return `
        <div class="mg-control-grid">
          <label>HUD Title<input id="mgi-c-kicker" type="text" value="${_escape(c.kicker || 'EVIDENCE ANALYSIS')}"></label>
          <label>Source Attribution<input id="mgi-c-src" type="text" value="${_escape(c.source_label || '')}"></label>
        </div>
        <label style="margin-top:6px">Evidence Cards (Code | Title | Description | Status)<textarea id="mgi-c-lines" rows="3">${_escape(evLines)}</textarea></label>
        <label style="margin-top:6px">Route / Connections (Node | Detail, one per line)<textarea id="mgi-c-conns" rows="3">${_escape(cnLines)}</textarea></label>`;
    }
    if (template === 'person_dossier') {
      const rLines = (c.rows || []).map(r => `${r.label || ''} | ${r.value || ''}`).join('\n');
      return `
        <div class="mg-control-grid">
          <label>Subject Name<input id="mgi-c-subj" type="text" value="${_escape(c.subject || c.person_name || '')}"></label>
          <label>Role / Age Subtitle<input id="mgi-c-sub" type="text" value="${_escape(c.subtitle || '')}"></label>
        </div>
        <div class="mg-control-grid" style="margin-top:6px">
          <label>File Header<input id="mgi-c-code" type="text" value="${_escape(c.file_code || 'CASEFILE SUBJECT DOSSIER')}"></label>
          <label>Stamp Badge<input id="mgi-c-badge" type="text" value="${_escape(c.badge || '')}"></label>
        </div>
        <label style="margin-top:6px">Profile Rows (Label | Value, one per line)<textarea id="mgi-c-lines" rows="4">${_escape(rLines)}</textarea></label>`;
    }
    if (template === 'audio_transcript') {
      return `
        <div class="mg-control-grid">
          <label>Channel / Dispatch Header<input id="mgi-c-hdr" type="text" value="${_escape(c.header || 'VERIFIED DISPATCH AUDIO')}"></label>
          <label>Timestamp<input id="mgi-c-ts" type="text" value="${_escape(c.timestamp || '')}"></label>
        </div>
        <label style="margin-top:6px">Speaker Attribution<input id="mgi-c-spk" type="text" value="${_escape(c.speaker || '')}"></label>
        <label style="margin-top:6px">Verbatim Quote<textarea id="mgi-c-quote" rows="3">${_escape(c.quote || '')}</textarea></label>`;
    }
    if (template === 'message_thread') {
      const mLines = (c.messages || []).map(m => `${m.side || 'in'} | ${m.sender || ''} | ${m.time || ''} | ${m.body || ''}`).join('\n');
      return `
        <div class="mg-control-grid">
          <label>Exhibit Header<input id="mgi-c-exh" type="text" value="${_escape(c.exhibit || 'DIGITAL EXTRACTION')}"></label>
          <label>Source Device<input id="mgi-c-dev" type="text" value="${_escape(c.device || '')}"></label>
        </div>
        <label style="margin-top:6px">Messages (in/out | Sender | Time | Message, one per line)<textarea id="mgi-c-lines" rows="4">${_escape(mLines)}</textarea></label>
        <label style="margin-top:6px">Signal / Cutoff Alert Banner<input id="mgi-c-alert" type="text" value="${_escape(c.alert || '')}"></label>`;
    }
    if (template === 'location_distance') {
      const sLines = (c.stops || []).map(s => `${s.title || ''} | ${s.sub || ''}`).join('\n');
      return `
        <label>Corridor Header<input id="mgi-c-cor" type="text" value="${_escape(c.corridor || 'ROUTE & TRAVEL WINDOW')}"></label>
        <div class="mg-control-grid" style="margin-top:6px">
          <label>Distance (Miles)<input id="mgi-c-mi" type="number" step="0.1" value="${Number(c.miles || 12)}"></label>
          <label>Travel Time (Minutes)<input id="mgi-c-min" type="number" step="1" value="${Number(c.minutes || 20)}"></label>
        </div>
        <label style="margin-top:6px">Waypoints (Location | Timestamp/Subline, up to 3)<textarea id="mgi-c-lines" rows="3">${_escape(sLines)}</textarea></label>
        <label style="margin-top:6px">Transit / Alibi Discrepancy Bar<input id="mgi-c-disc" type="text" value="${_escape(c.discrepancy || '')}"></label>`;
    }
    if (template === 'financial_trail') {
      const nLines = (c.nodes || []).map(n => `${n.date || ''} | ${n.title || ''} | ${n.sub || ''} | ${n.amount || '$0'}`).join('\n');
      return `
        <div class="mg-control-grid">
          <label>Exhibit Header<input id="mgi-c-exh" type="text" value="${_escape(c.exhibit || 'FORENSIC ACCOUNTING RECORD')}"></label>
          <label>Total Flagged Value ($)<input id="mgi-c-tot" type="number" step="100" value="${Number(c.total_value || 0)}"></label>
        </div>
        <label style="margin-top:6px">Trail Headline<input id="mgi-c-title" type="text" value="${_escape(c.headline || '')}"></label>
        <label style="margin-top:6px">Ledger Cards (Date | Title | Subline | $Amount, up to 3)<textarea id="mgi-c-lines" rows="3">${_escape(nLines)}</textarea></label>
        <label style="margin-top:6px">Audit Finding Banner<input id="mgi-c-find" type="text" value="${_escape(c.finding || '')}"></label>`;
    }
    // case_turning_point
    return `
      <div class="mg-control-grid">
        <label>Phase A Question<input id="mgi-c-q" type="text" value="${_escape(c.question || '')}"></label>
        <label>Pivot Date (e.g. NOV 11)<input id="mgi-c-date" type="text" value="${_escape(c.pivot_date || '')}"></label>
      </div>
      <div class="mg-control-grid" style="margin-top:6px">
        <label>Year<input id="mgi-c-yr" type="text" value="${_escape(c.year || '')}"></label>
        <label>Elapsed Context<input id="mgi-c-elapsed" type="text" value="${_escape(c.elapsed || '')}"></label>
      </div>
      <label style="margin-top:6px">Revelation Headline<input id="mgi-c-title" type="text" value="${_escape(c.headline || '')}"></label>
      <div class="mg-control-grid" style="margin-top:6px">
        <label>Status Banner<input id="mgi-c-status" type="text" value="${_escape(c.status || '')}"></label>
        <label>Subject Name<input id="mgi-c-person" type="text" value="${_escape(c.person_name || '')}"></label>
      </div>`;
  }

  function _collectCategoryFields(template, prevContent) {
    const next = { ...prevContent };
    const val = id => document.getElementById(id)?.value ?? '';
    if (template === 'investigative_findings') {
      next.kicker = val('mgi-c-kicker');
      next.title = val('mgi-c-title');
      next.person_name = val('mgi-c-person');
      next.person_role = val('mgi-c-role');
      next.subkicker = val('mgi-c-subkicker');
      next.quote = val('mgi-c-quote');
      next.quote_attribution = val('mgi-c-qattr');
      next.findings = val('mgi-c-lines').split('\n').map(l => l.trim()).filter(Boolean).map(l => {
        const [title = '', subline = '', status = 'DOCUMENTED'] = l.split('|').map(x => x.trim());
        return { title, subline, status };
      });
    } else if (template === 'chronological_timeline') {
      next.kicker = val('mgi-c-kicker');
      next.date_span = val('mgi-c-span');
      next.title = val('mgi-c-title');
      next.events = val('mgi-c-lines').split('\n').map(l => l.trim()).filter(Boolean).map(l => {
        const [date = '', event = '', detail = ''] = l.split('|').map(x => x.trim());
        return { date, event, detail };
      });
    } else if (template === 'conflicting_accounts') {
      next.verified_label = val('mgi-c-lhdr');
      next.first_speaker = val('mgi-c-lhdr');
      next.conflicting_label = val('mgi-c-rhdr');
      next.second_speaker = val('mgi-c-rhdr');
      next.first_account = val('mgi-c-left');
      next.verified = val('mgi-c-left');
      next.first_quote = val('mgi-c-quote');
      next.second_account = val('mgi-c-right');
      next.conflicting = val('mgi-c-right');
      next.highlights = val('mgi-c-hl').split(',').map(s => s.trim()).filter(Boolean);
    } else if (template === 'legal_proceedings') {
      next.court = val('mgi-c-court');
      next.proceeding = val('mgi-c-proc');
      next.defendant = val('mgi-c-def');
      next.judge = val('mgi-c-judge');
      next.charges = val('mgi-c-lines').split('\n').map(s => s.trim()).filter(Boolean);
      next.stamp = val('mgi-c-stamp');
      next.stamp_sub = val('mgi-c-stampsub');
      next.verdict = (next.stamp + ' ' + next.stamp_sub).trim();
    } else if (template === 'evidence_analysis') {
      next.kicker = val('mgi-c-kicker');
      next.source_label = val('mgi-c-src');
      next.evidence = val('mgi-c-lines').split('\n').map(l => l.trim()).filter(Boolean).map((l, i) => {
        const [code = `E0${i + 1}`, title = '', description = '', status = 'DOCUMENTED'] = l.split('|').map(x => x.trim());
        return { code, title, description, status };
      });
      next.connections = val('mgi-c-conns').split('\n').map(l => l.trim()).filter(Boolean).map((l, i, arr) => {
        const [title = '', detail = ''] = l.split('|').map(x => x.trim());
        return { title, detail, terminal: i === arr.length - 1 };
      });
    } else if (template === 'case_turning_point') {
      next.question = val('mgi-c-q');
      next.pivot_date = val('mgi-c-date');
      next.year = val('mgi-c-yr');
      next.elapsed = val('mgi-c-elapsed');
      next.headline = val('mgi-c-title');
      next.status = val('mgi-c-status');
      next.person_name = val('mgi-c-person');
    } else if (template === 'person_dossier') {
      next.subject = val('mgi-c-subj');
      next.person_name = next.subject;
      next.subtitle = val('mgi-c-sub');
      next.file_code = val('mgi-c-code');
      next.badge = val('mgi-c-badge');
      next.rows = val('mgi-c-lines').split('\n').map(l => l.trim()).filter(Boolean).map(l => {
        const [label = '', value = ''] = l.split('|').map(x => x.trim());
        return { label, value };
      });
    } else if (template === 'audio_transcript') {
      next.header = val('mgi-c-hdr');
      next.timestamp = val('mgi-c-ts');
      next.speaker = val('mgi-c-spk');
      next.quote = val('mgi-c-quote');
    } else if (template === 'message_thread') {
      next.exhibit = val('mgi-c-exh');
      next.device = val('mgi-c-dev');
      next.alert = val('mgi-c-alert');
      next.messages = val('mgi-c-lines').split('\n').map(l => l.trim()).filter(Boolean).map(l => {
        const [side = 'in', sender = '', time = '', body = ''] = l.split('|').map(x => x.trim());
        return { side: side === 'out' ? 'out' : 'in', sender, time, body };
      });
    } else if (template === 'location_distance') {
      next.corridor = val('mgi-c-cor');
      next.miles = Number(val('mgi-c-mi')) || 12;
      next.minutes = Number(val('mgi-c-min')) || 20;
      next.discrepancy = val('mgi-c-disc');
      next.stops = val('mgi-c-lines').split('\n').map(l => l.trim()).filter(Boolean).map(l => {
        const [title = '', sub = ''] = l.split('|').map(x => x.trim());
        return { title, sub };
      });
    } else if (template === 'financial_trail') {
      next.exhibit = val('mgi-c-exh');
      next.total_value = Number(val('mgi-c-tot')) || 0;
      next.headline = val('mgi-c-title');
      next.finding = val('mgi-c-find');
      next.nodes = val('mgi-c-lines').split('\n').map(l => l.trim()).filter(Boolean).map(l => {
        const [date = '', title = '', sub = '', amount = '$0'] = l.split('|').map(x => x.trim());
        return { date, title, sub, amount };
      });
    }
    return next;
  }

  async function _saveInspector(seq, listKey) {
    const start_s = Number(document.getElementById('mgi-start')?.value);
    const end_s = Number(document.getElementById('mgi-end')?.value);
    if (!Number.isFinite(start_s) || !Number.isFinite(end_s) || start_s < 0 || end_s - start_s < 3.0) {
      _toast('Sequence duration must be at least 3.0 seconds.');
      return;
    }
    const newTemplate = document.getElementById('mgi-template')?.value || seq.template;
    const placement = document.getElementById('mgi-placement')?.value || 'full_screen';
    const anchor = document.getElementById('mgi-anchor')?.value || 'lower-left';
    const asset_ref = document.getElementById('mgi-asset')?.value ?? '';
    const offset_x = (Number(document.getElementById('mgi-ox')?.value) || 0) / 100;
    const offset_y = (Number(document.getElementById('mgi-oy')?.value) || 0) / 100;
    const scale = Math.max(0.5, Math.min(1.5, (Number(document.getElementById('mgi-scale')?.value) || 100) / 100));

    // If user switched template category without editing the old template's fields, regenerate for new template
    const content = newTemplate === seq.template
      ? _collectCategoryFields(seq.template, seq.content || {})
      : { ...(seq.content || {}) };
    if (asset_ref) delete content.photo_path;

    const element_timings = {};
    document.querySelectorAll('[data-el-timing]').forEach(inp => {
      const v = Number(inp.value);
      if (Number.isFinite(v) && v >= 0) element_timings[inp.dataset.elTiming] = v;
    });

    const sfx_enabled = !!document.getElementById('mgi-sfx-en')?.checked;
    const sfx_gain_db = Number(document.getElementById('mgi-sfx-db')?.value) || 0;
    const sfx_events = [];
    document.querySelectorAll('#mgi-sfx-rows .mg-sfx-row').forEach((row, i) => {
      const enabled = !!row.querySelector('.mgi-ev-en')?.checked;
      const at_s = Math.max(0, Number(row.querySelector('.mgi-ev-at')?.value) || 0);
      const file = row.querySelector('.mgi-ev-file')?.value || '';
      const gain_db = Number(row.querySelector('.mgi-ev-db')?.value) || 0;
      if (file) sfx_events.push({ id: `sfx_${i}`, enabled, at_s, keyframe_s: at_s, file, gain_db, align: 'onset' });
    });

    const kitPalette = document.getElementById('mgi-kit-palette')?.value || '';
    const kitFont = document.getElementById('mgi-kit-font')?.value || 'design';
    const kitDim = Number(document.getElementById('mgi-kit-dim')?.value);
    const kitMirrorEl = document.getElementById('mgi-kit-mirror');
    const look = { ...(seq.look || {}) };
    if (kitPalette) look.palette = kitPalette; else delete look.palette;
    if (kitFont && kitFont !== 'design') look.font = kitFont; else delete look.font;
    if (Number.isFinite(kitDim)) look.dim = kitDim;
    if (kitMirrorEl) look.mirror = !!kitMirrorEl.checked;
    if (placement === 'overlay') look.background = 'footage';
    else if (look.background === 'footage') delete look.background;

    const stColors = {};
    document.querySelectorAll('#mg-inspector-box [data-st-hex]').forEach(inp => {
      let v = inp.value.trim().toUpperCase();
      if (v && !v.startsWith('#')) v = '#' + v;
      if (/^#[0-9A-F]{6}$/.test(v)) stColors[inp.dataset.stHex] = v;
    });
    const prevSt = seq.styling || {};
    const prevStCols = prevSt.colors || {};
    const nextIcon = document.getElementById('mgi-st-icon')?.value || prevSt.icon || 'none';
    const nextTex = document.getElementById('mgi-st-texture')?.value || prevSt.texture || 'clean';
    const nextPhotoGrade = document.getElementById('mgi-st-photo')?.value || prevSt.photo_treatment || 'natural';
    const nextLocked = !!document.getElementById('mgi-st-locked')?.checked;
    const nextPalKey = document.getElementById('mgi-st-palette')?.value || '';
    const colorsChanged = Object.keys(stColors).some(k => stColors[k] !== String(prevStCols[k] || '').toUpperCase());
    const stylingChanged = colorsChanged
      || nextIcon !== (prevSt.icon || 'none')
      || nextTex !== (prevSt.texture || 'clean')
      || nextPhotoGrade !== (prevSt.photo_treatment || 'natural')
      || nextLocked !== !!prevSt.locked
      || (nextPalKey && nextPalKey !== prevSt.palette);

    const styling = stylingChanged ? {
      ...prevSt,
      mode: 'manual',
      palette: nextPalKey || prevSt.palette || 'custom',
      colors: { ...prevStCols, ...stColors },
      icon: nextIcon,
      texture: nextTex,
      photo_treatment: nextPhotoGrade,
      locked: nextLocked,
      manual_overrides: {
        ...(prevSt.manual_overrides || {}),
        colors: { ...((prevSt.manual_overrides || {}).colors || {}), ...stColors },
        icon: nextIcon,
        texture: nextTex,
        photo_treatment: nextPhotoGrade,
        ...(nextPalKey ? { palette: nextPalKey } : {}),
      },
    } : prevSt;

    const updated = {
      ...seq,
      template: newTemplate,
      placement,
      anchor,
      asset_ref,
      start_s,
      end_s,
      offset_x,
      offset_y,
      scale,
      look,
      styling,
      content,
      element_timings,
      sfx_enabled,
      sfx_gain_db,
      sfx_events,
    };

    const list = (_state.settings[listKey] || []).map(item => item.id === seq.id ? updated : item);
    _selectedId = seq.id;
    await _patch({ [listKey]: list });
    _previewSequence(seq.id, true);
  }

  // ---------- Card & Toolbar Actions ----------

  async function _stylingAction(payload, previewSeqId) {
    try {
      const res = await _fetchJSON(_url('/styling'), { method: 'POST', body: JSON.stringify(payload) });
      _state.settings = res.settings || _state.settings;
      _state.catalogue = res.catalogue || _state.catalogue;
      if (typeof P !== 'undefined' && P?.id === _pid()) P.motion_graphics = _state.settings;
      (res.affected_ids || []).forEach(aid => liveCache.delete(aid));
      window.mgRenderTrack?.();
      if (typeof docUpdatePosition === 'function' && P?.edit_mode === 'documentary') docUpdatePosition();
      _render();
      const targetId = previewSeqId || _selectedId;
      if (targetId && _findSeq(targetId)) {
        _previewSequence(targetId, true);
      }
    } catch (err) {
      _toast('Styling update failed: ' + (err.message || err));
    }
  }

  async function _handleCardAction(listKey, act, id) {
    const found = _findSeq(id);
    if (!found) return;
    const seq = found.seq;

    if (act === 'preview') {
      _selectedId = id;
      return _previewSequence(id);
    }
    if (act === 'shuffle') {
      _selectedId = id;
      return _stylingAction({ action: 'shuffle', id, apply_scope: 'one' }, id);
    }
    if (act === 'edit') {
      _selectedId = id;
      _editingTarget = { id, listKey: found.listKey };
      _renderInspector();
      document.getElementById('mg-inspector-box')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      return;
    }
    if (act === 'seek') {
      window.closeMotionGraphics();
      if (typeof docSeekTimeline === 'function') docSeekTimeline(seq.start_s, false);
      return;
    }
    if (act === 'regenerate') {
      try {
        const res = await _fetchJSON(_url('/regenerate'), { method: 'POST', body: JSON.stringify({ id }) });
        _state.settings = res.settings;
        _state.catalogue = res.catalogue || _state.catalogue;
        if (typeof P !== 'undefined' && P?.id === _pid()) P.motion_graphics = _state.settings;
        _selectedId = id;
        _render();
      } catch (err) {
        _toast('Regenerate failed: ' + err.message);
      }
      return;
    }
    if (act === 'accept') {
      if ((_state.settings.sequences || []).some(s => s.enabled !== false && s.start_s < seq.end_s && s.end_s > seq.start_s)) {
        _toast('Timeline range overlaps an existing approved sequence. Adjust IN/OUT or remove the overlapping sequence first.');
        return;
      }
      const current = _state.settings.sequences || [];
      const remaining = (_state.settings.suggestions || []).filter(s => s.id !== id);
      _selectedId = id;
      return _patch({ sequences: current.concat([{ ...seq, approved: true, enabled: true }]), suggestions: remaining });
    }
    if (act === 'reject') {
      if (_editingTarget?.id === id) _editingTarget = null;
      return _patch({ suggestions: (_state.settings.suggestions || []).filter(s => s.id !== id) });
    }
    if (act === 'remove') {
      if (_editingTarget?.id === id) _editingTarget = null;
      return _patch({ sequences: (_state.settings.sequences || []).filter(s => s.id !== id) });
    }
  }

  async function _approveAll() {
    const sugs = _state.settings.suggestions || [];
    if (!sugs.length) return;
    const kept = (_state.settings.sequences || []).slice();
    const leftover = [];
    for (const sug of sugs) {
      if (kept.some(s => s.enabled !== false && s.start_s < sug.end_s && s.end_s > sug.start_s)) {
        leftover.push(sug);
      } else {
        kept.push({ ...sug, approved: true, enabled: true });
      }
    }
    kept.sort((a, b) => a.start_s - b.start_s);
    await _patch({ sequences: kept, suggestions: leftover });
  }

  async function _openManualCreator() {
    const bytes = new Uint8Array(6);
    crypto.getRandomValues(bytes);
    const id = 'mg_' + Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
    const existing = _state.settings.sequences || [];
    const lastEnd = existing.length ? Math.max(...existing.map(s => Number(s.end_s) || 0)) : 5;
    const start_s = Math.round((lastEnd + 4) * 10) / 10;
    const end_s = start_s + 7.0;
    const newSeq = {
      id,
      template: 'investigative_findings',
      enabled: true,
      placement: _state.settings.placement === 'overlay' ? 'overlay' : 'full_screen',
      anchor: 'lower-left',
      start_s,
      end_s,
      confidence: 1.0,
      reason: 'Curated manual sequence',
      editorial_reason: 'Curated manual sequence',
      content: {
        kicker: 'CASE BRIEFING',
        title: 'INVESTIGATIVE FINDINGS',
        subkicker: 'DOCUMENTED RECORD',
        findings: [
          { title: 'PRIMARY FINDING', subline: 'Documented in case record', status: 'CONFIRMED' },
          { title: 'SECONDARY FINDING', subline: 'Under official review', status: 'POSSIBLE' },
        ],
      },
      sfx_enabled: true,
      sfx_gain_db: 0,
    };
    _selectedId = id;
    _editingTarget = { id, listKey: 'sequences' };
    await _patch({ sequences: existing.concat([newSeq]) });
  }

  // ---------- Server API calls ----------

  async function _patch(values) {
    try {
      const res = await _fetchJSON(_url(), { method: 'PATCH', body: JSON.stringify(values) });
      _state = { ..._state, ...res };
      if (typeof P !== 'undefined' && P?.id === _pid()) P.motion_graphics = _state.settings;
      liveCache.clear();
      window.mgRenderTrack?.();
      if (typeof docUpdatePosition === 'function' && P?.edit_mode === 'documentary') docUpdatePosition();
      _render();
    } catch (err) {
      _toast('Could not save settings: ' + err.message);
    }
  }

  async function _analyse() {
    const btn = document.getElementById('mg-analyse');
    if (btn) { btn.disabled = true; btn.textContent = 'Analysing script, SRT & audio…'; }
    try {
      const data = await _fetchJSON(_url('/analyse'), { method: 'POST' });
      _state.analysis = data.analysis;
      _state.settings = data.settings || { ..._state.settings, suggestions: data.suggestions };
      _state.catalogue = data.catalogue || _state.catalogue;
      _state.signature = data.signature;
      if (data.suggestions && data.suggestions.length) {
        _selectedId = data.suggestions[0].id;
      }
      _render();
    } catch (err) {
      _toast('Analysis could not run: ' + err.message);
      if (btn) { btn.disabled = false; btn.textContent = 'Analyse Documentary & Generate'; }
    }
  }

  async function _previewSequence(id, silentIfMissing) {
    const found = _findSeq(id);
    if (!found) return;
    const myToken = ++_pollToken;
    try {
      const result = await _fetchJSON(_url('/preview'), { method: 'POST', body: JSON.stringify({ id }) });
      if (myToken !== _pollToken) return;
      _pollPreview(result.url, myToken, !!result.ready);
    } catch (err) {
      if (!silentIfMissing) _toast('Preview failed: ' + err.message);
    }
  }

  function _pollPreview(url, token, alreadyReady) {
    const video = document.getElementById('mg-preview-video');
    const empty = document.getElementById('mg-preview-empty');
    if (!video) return;

    const showVideo = () => {
      video.muted = false;
      video.src = url + '?t=' + Date.now();
      video.style.display = 'block';
      if (empty) empty.style.display = 'none';
    };
    if (alreadyReady) {
      showVideo();
      return;
    }

    let attempts = 0;
    const tick = async () => {
      if (token !== _pollToken || !video.isConnected) return;
      attempts++;
      try {
        const head = await fetch(url, { method: 'HEAD' });
        if (head.status === 400) {
          if (empty) { empty.textContent = 'Preview render error — check sequence fields'; empty.style.display = 'flex'; }
          return;
        }
        if (head.ok) {
          showVideo();
          return;
        }
      } catch (_) { /* retry */ }
      if (attempts < 160) setTimeout(tick, 450);
      else if (empty) { empty.textContent = 'Preview timed out'; empty.style.display = 'flex'; }
    };
    if (empty) { empty.textContent = 'Rendering 24fps preview + synced SFX…'; empty.style.display = 'flex'; }
    video.style.display = 'none';
    tick();
  }

  async function _saveDesign() {
    const tScale = Math.max(0.65, Math.min(1.5, (Number(document.getElementById('mg-title-scale')?.value) || 100) / 100));
    const bScale = Math.max(0.65, Math.min(1.5, (Number(document.getElementById('mg-body-scale')?.value) || 100) / 100));
    await _patch({ design: { ...(_state.settings.design || {}), title_scale: tScale, body_scale: bScale } });
  }

  async function _saveSfx() {
    const enabled = !!document.getElementById('mg-sfx-enabled')?.checked;
    const speech_aware = !!document.getElementById('mg-sfx-speech')?.checked;
    const global_gain_db = Math.max(-48, Math.min(0, Number(document.getElementById('mg-sfx-gain')?.value ?? -18)));
    await _patch({ sfx: { enabled, global_gain_db, speech_aware } });
  }

  // ---------- Program Monitor & Timeline Integration ----------

  const liveCache = new Map();
  let liveKey = '';
  let trackKey = '';
  let activeMonitorState = { t: 0, playing: false, kind: 'narration', alreadyBurnedIn: false };

  function liveAsset(seq, settings, pid) {
    const key = JSON.stringify([pid, seq.id, seq.start_s, seq.end_s, seq.template, seq.placement, seq.look, seq.immersive, seq.styling, seq.content, seq.sfx_enabled, seq.sfx_gain_db, settings.design, settings.sfx]);
    if (!liveCache.has(key)) {
      const entry = { url: null, error: null };
      liveCache.set(key, entry);
      (async () => {
        try {
          if (typeof P === 'undefined' || P?.id !== pid) return;
          const result = await _fetchJSON('/api/projects/' + pid + '/motion-graphics/preview', {
            method: 'POST',
            body: JSON.stringify({ id: seq.id, for_monitor: true }),
          });
          if (result.ready) {
            entry.url = result.url;
            window.mgRenderTrack?.();
            if (typeof docUpdatePosition === 'function' && P?.id === pid) docUpdatePosition();
            return;
          }
          for (let i = 0; i < 240; i++) {
            if (P?.id !== pid) return;
            const r = await fetch(result.url, { method: 'HEAD' });
            if (r.ok) {
              entry.url = result.url;
              window.mgRenderTrack?.();
              if (typeof docUpdatePosition === 'function' && P?.id === pid) docUpdatePosition();
              return;
            }
            if (r.status === 400) throw new Error('Preview failed');
            await new Promise(res => setTimeout(res, 500));
          }
          throw new Error('Preview timed out');
        } catch (e) {
          entry.error = e.message;
          window.mgRenderTrack?.();
          setTimeout(() => {
            if (liveCache.get(key) === entry && !entry.url) liveCache.delete(key);
          }, 3000);
        }
      })();
    }
    return liveCache.get(key);
  }

  function _activeMonitorSeq(t, kind) {
    const settings = (typeof P !== 'undefined' && P?.motion_graphics) || {};
    if (!settings.enabled || kind !== 'narration') return null;
    const cats = settings.categories || {};
    return (settings.sequences || []).find(
      s => s.enabled !== false && cats[s.template] !== false && t >= s.start_s && t < s.end_s
    ) || null;
  }

  window.mgHidesCaptionsAt = function (t) {
    const seq = _activeMonitorSeq(t, 'narration');
    return !!(seq && seq.hide_captions !== false);
  };

  // ---------- Simple Individual Motion Graphics Inspector ----------

  const _indivRoleDefs = [
    { key: 'heading_color', label: 'Heading', swatches: ['#F8FAFC', '#F4F1EA', '#E2E8F0', '#FEF3C7', '#E0F2FE', '#F3E8FF'] },
    { key: 'accent_color', label: 'Accent', swatches: ['#E5B55C', '#38BDF8', '#FBBF24', '#34D399', '#FB7185', '#A78BFA'] },
    { key: 'body_color', label: 'Body text', swatches: ['#E2E8F0', '#F4F1EA', '#FFFFFF', '#CBD5E1', '#E7E5E4', '#DBEAFE'] },
    { key: 'secondary_color', label: 'Secondary', swatches: ['#94A3B8', '#A8A29E', '#CBD5E1', '#7DD3FC', '#FCD34D', '#A1A1AA'] },
  ];
  let _indivActiveSeqId = '';
  let _indivPreviewUrl = '';
  let _indivPollTimer = 0;
  let _indivSaving = false;
  let _indivSliderDebounce = 0;

  function _indivFindSeq(seqId) {
    const settings = (typeof P !== 'undefined' && P?.motion_graphics) || {};
    const list = settings.sequences || [];
    const idx = list.findIndex(s => s && s.id === seqId);
    if (idx < 0) return null;
    return { seq: list[idx], index: idx, list };
  }

  function _indivTemplateLabel(template) {
    const map = {
      investigative_findings: 'Investigative Findings',
      chronological_timeline: 'Chronological Timeline',
      conflicting_accounts: 'Conflicting Accounts',
      legal_proceedings: 'Legal Proceedings',
      evidence_analysis: 'Evidence Analysis',
      case_turning_point: 'Case Turning Point',
      person_dossier: 'Person Dossier',
      audio_transcript: 'Audio Transcript',
      message_thread: 'Message Thread',
      location_distance: 'Location & Distance',
      financial_trail: 'Financial Trail',
    };
    return map[template] || String(template || '').replace(/_/g, ' ');
  }

  function _indivSupportsLeftRight(seq) {
    if (typeof seq.supports_left_right === 'boolean') return seq.supports_left_right;
    if (typeof seq.immersive_resolved?.supports_left_right === 'boolean') return seq.immersive_resolved.supports_left_right;
    return !['conflicting_accounts', 'contradiction_comparison', 'contradiction'].includes(seq.template);
  }

  function _indivCurrentLocalTime(seq) {
    if (!seq) return 0.8;
    const dur = Math.max(0.5, Number(seq.end_s - seq.start_s) || 5.0);
    const filmT = Number(activeMonitorState?.t ?? 0);
    if (filmT >= seq.start_s && filmT <= seq.end_s) {
      return Math.max(0, Math.min(dur - 0.02, filmT - seq.start_s));
    }
    return Number(seq.immersive_resolved?.stages?.analysis_t || Math.min(dur * 0.35, 1.1));
  }

  function _indivSyncWithMainPlayhead(filmT, playing) {
    if (!_indivActiveSeqId || typeof P === 'undefined' || !P) return;
    const found = _indivFindSeq(_indivActiveSeqId);
    if (!found) return;
    const { seq } = found;
    const dur = Math.max(0.5, Number(seq.end_s - seq.start_s) || 5.0);
    const inRange = filmT >= seq.start_s - 0.05 && filmT <= seq.end_s + 0.05;
    const localT = inRange
      ? Math.max(0, Math.min(dur - 0.02, filmT - seq.start_s))
      : (filmT < seq.start_s ? 0 : Math.max(0, dur - 0.04));

    const vid = document.getElementById('mg-indiv-video');
    if (vid && vid.src && vid.readyState >= 1) {
      if (playing && inRange) {
        if (Math.abs(vid.currentTime - localT) > 0.11) {
          try { vid.currentTime = localT; } catch (_) {}
        }
        if (vid.paused) vid.play().catch(() => { vid.muted = true; vid.play().catch(() => {}); });
      } else {
        if (!vid.paused) vid.pause();
        if (Math.abs(vid.currentTime - localT) > 0.025) {
          if (typeof window._coalescedVideoSeek === 'function') window._coalescedVideoSeek(vid, localT);
          else { try { vid.currentTime = localT; } catch (_) {} }
        }
      }
    } else if (!playing) {
      _indivRequestLiveFrame(seq, localT);
    }
  }

  function _indivSyncTimelineSelection() {
    const track = document.getElementById('mg-timeline-track');
    if (!track) return;
    track.querySelectorAll('.mg-timeline-clip').forEach(node => {
      node.classList.toggle('is-selected', node.dataset.mgId === _indivActiveSeqId);
    });
  }

  function _indivSetInspectorChrome(active, codeLabel) {
    const titleSpan = document.querySelector('.inspector-panel .panel-title > span:first-child');
    const numSpan = document.getElementById('shot-number');
    if (active) {
      if (titleSpan) titleSpan.textContent = 'Motion inspector';
      if (numSpan) numSpan.textContent = codeLabel || 'MG';
      const closeCtx = document.getElementById('inspector-close-ctx');
      if (closeCtx) closeCtx.hidden = false;
    } else {
      if (titleSpan) titleSpan.textContent = 'Audio inspector';
    }
  }

  let _indivFrameInflight = false;
  let _indivPendingFrameT = null;
  let _indivStyleNonce = 0;

  function _indivRequestLiveFrame(seq, localT) {
    if (!P || !seq) return;
    const poster = document.getElementById('mg-indiv-poster');
    if (!poster) return;
    if (_indivFrameInflight) {
      _indivPendingFrameT = localT;
      return;
    }
    _indivFrameInflight = true;
    const url = `/api/projects/${encodeURIComponent(P.id)}/motion-graphics/frame?id=${encodeURIComponent(seq.id)}&t=${Number(localT || 0).toFixed(2)}&n=${_indivStyleNonce}`;
    const pre = new Image();
    pre.onload = () => {
      _indivFrameInflight = false;
      const curPoster = document.getElementById('mg-indiv-poster');
      if (curPoster && _indivActiveSeqId === seq.id) {
        curPoster.src = url;
        curPoster.hidden = false;
      }
      if (_indivPendingFrameT !== null && _indivActiveSeqId === seq.id) {
        const nextT = _indivPendingFrameT;
        _indivPendingFrameT = null;
        _indivRequestLiveFrame(seq, nextT);
      }
    };
    pre.onerror = () => {
      _indivFrameInflight = false;
      _indivPendingFrameT = null;
    };
    pre.src = url;
  }

  window.mgCloseIndividualInspector = function (silent = false) {
    if (!_indivActiveSeqId) return;
    _indivActiveSeqId = '';
    _indivPreviewUrl = '';
    _indivFrameInflight = false;
    _indivPendingFrameT = null;
    if (_indivPollTimer) {
      clearTimeout(_indivPollTimer);
      _indivPollTimer = 0;
    }
    const vid = document.getElementById('mg-indiv-video');
    if (vid) {
      try { vid.pause(); vid.removeAttribute('src'); vid.load(); } catch (_) {}
    }
    _indivSetInspectorChrome(false, '');
    _indivSyncTimelineSelection();
    if (!silent) {
      if (typeof window.clearInspectorContext === 'function') window.clearInspectorContext();
      else if (typeof renderInspector === 'function') renderInspector(true);
    }
  };

  window.mgOpenIndividualInspector = function (seqId) {
    if (!seqId || typeof P === 'undefined' || !P) return;
    const found = _indivFindSeq(seqId);
    if (!found) return;
    _indivActiveSeqId = seqId;
    _indivPreviewUrl = '';
    const { seq } = found;
    const seekAt = Math.min(seq.end_s - 0.15, seq.start_s + 0.45);
    if (typeof docSeekTimeline === 'function' && P.edit_mode === 'documentary') {
      docSeekTimeline(seekAt, false);
    } else if (typeof seekEditor === 'function') {
      seekEditor(seekAt, false);
    }
    _indivRenderPanel(true);
    _indivSyncTimelineSelection();
  };

  window.mgRenderIndividualInspectorIfActive = function () {
    if (!_indivActiveSeqId || typeof P === 'undefined' || !P) return false;
    const found = _indivFindSeq(_indivActiveSeqId);
    if (!found) {
      _indivActiveSeqId = '';
      _indivSetInspectorChrome(false, '');
      return false;
    }
    if (!document.getElementById('mg-indiv-inspector') || document.getElementById('mg-indiv-inspector')?.dataset.seqId !== _indivActiveSeqId) {
      _indivRenderPanel(true);
    }
    return true;
  };

  async function _indivLoadPreview(seq, seekLocalT = null, autoPlay = false) {
    if (!P || !seq || _indivActiveSeqId !== seq.id) return;
    const pid = P.id;
    const seqId = seq.id;
    if (_indivPollTimer) {
      clearTimeout(_indivPollTimer);
      _indivPollTimer = 0;
    }
    const statusBadge = document.getElementById('mg-indiv-preview-status');
    try {
      const res = await _fetchJSON('/api/projects/' + pid + '/motion-graphics/preview', {
        method: 'POST',
        body: JSON.stringify({ id: seqId, for_monitor: false }),
      });
      if (_indivActiveSeqId !== seqId || P?.id !== pid) return;
      const attachUrl = url => {
        const vid = document.getElementById('mg-indiv-video');
        if (!vid || _indivActiveSeqId !== seqId) return;
        if (statusBadge) statusBadge.hidden = true;
        if (_indivPreviewUrl !== url) {
          _indivPreviewUrl = url;
          vid.style.opacity = '0';
          vid.muted = true;
          vid.src = url;
          vid.onloadeddata = () => {
            vid.style.opacity = '1';
            if (statusBadge) statusBadge.hidden = true;
          };
          vid.onloadedmetadata = () => {
            const dur = Math.max(0.5, Number(seq.end_s - seq.start_s) || vid.duration || 4);
            const target = seekLocalT !== null ? seekLocalT : _indivCurrentLocalTime(seq);
            try { vid.currentTime = Math.max(0, Math.min(dur - 0.02, target)); } catch (_) {}
            if (autoPlay || activeMonitorState.playing) vid.play().catch(() => {});
          };
          vid.load();
        } else if (seekLocalT !== null) {
          vid.style.opacity = '1';
          try { vid.currentTime = seekLocalT; } catch (_) {}
          if (autoPlay) vid.play().catch(() => {});
        }
      };
      if (res.ready) {
        attachUrl(res.url);
        return;
      }
      // Show the instant real-time rendered frame immediately — no black Updating box!
      _indivRequestLiveFrame(seq, seekLocalT !== null ? seekLocalT : _indivCurrentLocalTime(seq));
      if (statusBadge) statusBadge.hidden = true;
      const poll = async attempt => {
        if (_indivActiveSeqId !== seqId || P?.id !== pid) return;
        try {
          const head = await fetch(res.url, { method: 'HEAD' });
          if (head.ok) {
            attachUrl(res.url);
            return;
          }
          if (head.status === 400) {
            return;
          }
        } catch (_) {}
        if (attempt < 160) {
          _indivPollTimer = setTimeout(() => poll(attempt + 1), 220);
        }
      };
      poll(0);
    } catch (_) {
      if (statusBadge) {
        statusBadge.hidden = false;
        statusBadge.textContent = 'Preview unavailable';
      }
    }
  }

  async function _indivApplyPatch(payload) {
    if (_indivSaving || !_indivActiveSeqId || !P) return;
    const pid = P.id;
    const seqId = _indivActiveSeqId;
    const vid = document.getElementById('mg-indiv-video');
    const keepTime = vid ? Number(vid.currentTime || 0) : null;
    _indivSaving = true;
    const statusBadge = document.getElementById('mg-indiv-preview-status');
    if (statusBadge) {
      statusBadge.hidden = false;
      statusBadge.textContent = 'Updating…';
    }
    try {
      const res = await _fetchJSON('/api/projects/' + pid + '/motion-graphics/individual', {
        method: 'POST',
        body: JSON.stringify({ id: seqId, ...payload }),
      });
      if (P?.id !== pid) return;
      if (res.settings) P.motion_graphics = res.settings;
      _indivStyleNonce++;
      trackKey = '';
      liveKey = '';
      window.mgRenderTrack?.();
      const found = _indivFindSeq(seqId);
      if (found) {
        liveAsset(found.seq, P.motion_graphics, pid);
        if (typeof docUpdatePosition === 'function' && P.edit_mode === 'documentary') docUpdatePosition();
        else if (typeof updatePosition === 'function') updatePosition();
      }
      _indivPreviewUrl = '';
      _indivRenderPanel(false, keepTime);
    } catch (err) {
      if (typeof toast === 'function') toast(err.message || 'Could not update motion graphic.');
      if (statusBadge) statusBadge.hidden = true;
    } finally {
      _indivSaving = false;
    }
  }

  function _indivRenderPanel(initialSeek = false, preserveLocalTime = null) {
    const host = document.getElementById('inspector-content');
    if (!host || !_indivActiveSeqId || !P) return;
    const found = _indivFindSeq(_indivActiveSeqId);
    if (!found) return;
    const { seq, index } = found;
    const mgCode = 'MG' + String(index + 1).padStart(2, '0');
    const catName = seq.template_name || _indivTemplateLabel(seq.template);
    _indivSetInspectorChrome(true, mgCode);

    const imm = seq.immersive_resolved || {};
    const rawImm = seq.immersive || {};
    const bgMode = rawImm.background_treatment || imm.background_treatment || 'default';
    const isPureBlack = bgMode === 'pure_black';
    const bgBlur = Number.isFinite(Number(rawImm.background_blur))
      ? Number(rawImm.background_blur)
      : (Number.isFinite(Number(imm.background_blur)) ? Number(imm.background_blur) : 55);
    const bgOpacity = Number.isFinite(Number(rawImm.background_opacity))
      ? Number(rawImm.background_opacity)
      : (Number.isFinite(Number(imm.background_opacity)) ? Number(imm.background_opacity) : 34);

    const supportsMediaBox = typeof imm.supports_media_box === 'boolean'
      ? imm.supports_media_box
      : ['investigative_findings', 'legal_proceedings', 'evidence_analysis', 'case_turning_point', 'person_dossier'].includes(seq.template);
    const showMediaBox = supportsMediaBox && (typeof rawImm.show_media_box === 'boolean'
      ? rawImm.show_media_box
      : !!imm.show_media_box);
    const supportsLR = _indivSupportsLeftRight(seq) && (supportsMediaBox ? showMediaBox : true);
    const boxPos = rawImm.media_position || imm.media_position || 'left';

    const roleColors = {
      heading_color: String(rawImm.heading_color || imm.heading_color || '#F4F1EA').toUpperCase(),
      accent_color: String(rawImm.accent_color || imm.accent_color || '#F2B33D').toUpperCase(),
      body_color: String(rawImm.body_color || rawImm.text_color || imm.body_color || '#F4F1EA').toUpperCase(),
      secondary_color: String(rawImm.secondary_color || imm.secondary_color || '#8E9AB3').toUpperCase(),
    };

    const dur = Math.max(0.5, Number((seq.end_s - seq.start_s).toFixed(2)) || 5.0);
    const isPortrait = P.format === 'portrait';
    const initT = preserveLocalTime !== null
      ? Math.min(dur, Math.max(0, preserveLocalTime))
      : _indivCurrentLocalTime(seq);

    host.innerHTML = `
      <div class="mg-indiv-inspector" id="mg-indiv-inspector" data-seq-id="${_escape(seq.id)}">
        <div class="mg-indiv-header">
          <div class="mg-indiv-id">
            <strong>${_escape(mgCode)}</strong>
            <span>${_escape(catName)}</span>
          </div>
          <button type="button" class="mg-indiv-close" id="mg-indiv-close" aria-label="Close motion graphic inspector" title="Close">×</button>
        </div>

        <div class="mg-indiv-stage-wrap${isPortrait ? ' is-portrait' : ''}">
          <img id="mg-indiv-poster" class="mg-indiv-poster" src="/api/projects/${encodeURIComponent(P.id)}/motion-graphics/frame?id=${encodeURIComponent(seq.id)}&t=${initT.toFixed(2)}&n=${_indivStyleNonce}" alt="">
          <video id="mg-indiv-video" muted playsinline preload="auto" style="opacity:0;transition:opacity .12s ease"></video>
          <span class="mg-indiv-badge" id="mg-indiv-preview-status" hidden></span>
        </div>

        <div class="mg-indiv-section">
          <label class="mg-indiv-check-row${supportsMediaBox ? '' : ' is-disabled'}" for="mg-indiv-show-media" ${supportsMediaBox ? '' : 'title="Original design for this category does not use a picture/video box"'}>
            <input type="checkbox" id="mg-indiv-show-media" ${showMediaBox ? 'checked' : ''} ${supportsMediaBox ? '' : 'disabled'}>
            <span>Show picture / video</span>
          </label>
          <div class="mg-indiv-seg${supportsLR ? '' : ' is-disabled'}" role="radiogroup" aria-label="Media box position">
            <button type="button" class="${boxPos === 'left' && supportsLR ? 'is-on' : ''}" data-box-pos="left" ${supportsLR ? '' : 'disabled title="Not compatible with this category’s original layout"'}>Left</button>
            <button type="button" class="${boxPos === 'right' && supportsLR ? 'is-on' : ''}" data-box-pos="right" ${supportsLR ? '' : 'disabled title="Not compatible with this category’s original layout"'}>Right</button>
          </div>
        </div>

        <div class="mg-indiv-section">
          <span class="mg-indiv-label">Background</span>
          <div class="mg-indiv-seg" role="radiogroup" aria-label="Background treatment">
            <button type="button" class="${bgMode === 'scene_blended' ? 'is-on' : ''}" data-bg-mode="scene_blended">Scene Blended</button>
            <button type="button" class="${bgMode === 'pure_black' ? 'is-on' : ''}" data-bg-mode="pure_black">Pure Black</button>
          </div>
          <div class="mg-indiv-sliders${isPureBlack ? ' is-disabled' : ''}">
            <div class="mg-indiv-slider-row">
              <div class="mg-indiv-slider-head">
                <span>Background Blur</span>
                <strong id="mg-indiv-bg-blur-val">${Math.round(bgBlur)}%</strong>
              </div>
              <input type="range" id="mg-indiv-bg-blur" min="0" max="100" step="1" value="${Math.round(bgBlur)}" ${isPureBlack ? 'disabled' : ''}>
            </div>
            <div class="mg-indiv-slider-row">
              <div class="mg-indiv-slider-head">
                <span>Background Opacity</span>
                <strong id="mg-indiv-bg-opacity-val">${Math.round(bgOpacity)}%</strong>
              </div>
              <input type="range" id="mg-indiv-bg-opacity" min="0" max="100" step="1" value="${Math.round(bgOpacity)}" ${isPureBlack ? 'disabled' : ''}>
            </div>
          </div>
        </div>

        <div class="mg-indiv-section">
          <span class="mg-indiv-label">Colours</span>
          <div class="mg-indiv-role-list">
            ${_indivRoleDefs.map(role => {
              const curHex = roleColors[role.key];
              const pickerHex = /^#[0-9A-F]{6}$/i.test(curHex) ? curHex : role.swatches[0];
              return `
              <div class="mg-indiv-role-row" data-color-role="${role.key}">
                <div class="mg-indiv-role-top">
                  <span class="mg-indiv-role-name">${_escape(role.label)}</span>
                  <div class="mg-indiv-role-swatches">
                    ${role.swatches.map(hx => `<button type="button" class="mg-indiv-swatch${curHex === hx ? ' is-on' : ''}" style="background:${hx}" data-role-swatch="${hx}" data-role-key="${role.key}" aria-label="${role.label} ${hx}" title="${hx}"></button>`).join('')}
                  </div>
                </div>
                <div class="mg-indiv-hex-row">
                  <input type="color" data-role-picker="${role.key}" value="${pickerHex}" aria-label="${_escape(role.label)} colour picker">
                  <input type="text" data-role-hex="${role.key}" value="${_escape(curHex)}" maxlength="7" spellcheck="false" aria-label="${_escape(role.label)} HEX colour">
                </div>
              </div>`;
            }).join('')}
          </div>
        </div>

        <div class="mg-indiv-footer">
          <button type="button" class="mg-indiv-reset" id="mg-indiv-reset">Reset</button>
        </div>
      </div>
    `;

    const rootEl = document.getElementById('mg-indiv-inspector');

    document.getElementById('mg-indiv-close')?.addEventListener('click', () => {
      window.mgCloseIndividualInspector(false);
    });

    document.getElementById('mg-indiv-show-media')?.addEventListener('change', ev => {
      _indivApplyPatch({ action: 'update', show_media_box: !!ev.target.checked });
    });

    rootEl?.querySelectorAll('[data-box-pos]').forEach(btn => {
      btn.addEventListener('click', () => {
        if (btn.disabled) return;
        const nextPos = btn.dataset.boxPos;
        if (nextPos && nextPos !== boxPos) {
          _indivApplyPatch({ action: 'update', media_position: nextPos });
        }
      });
    });

    rootEl?.querySelectorAll('[data-bg-mode]').forEach(btn => {
      btn.addEventListener('click', () => {
        const nextBg = btn.dataset.bgMode;
        if (nextBg && nextBg !== bgMode) {
          _indivApplyPatch({ action: 'update', background_treatment: nextBg });
        }
      });
    });

    const blurSlider = document.getElementById('mg-indiv-bg-blur');
    const blurValEl = document.getElementById('mg-indiv-bg-blur-val');
    blurSlider?.addEventListener('input', () => {
      if (blurValEl) blurValEl.textContent = `${Math.round(Number(blurSlider.value) || 0)}%`;
    });
    blurSlider?.addEventListener('change', () => {
      clearTimeout(_indivSliderDebounce);
      const v = Math.max(0, Math.min(100, Math.round(Number(blurSlider.value) || 0)));
      _indivApplyPatch({ action: 'update', background_blur: v });
    });

    const opSlider = document.getElementById('mg-indiv-bg-opacity');
    const opValEl = document.getElementById('mg-indiv-bg-opacity-val');
    opSlider?.addEventListener('input', () => {
      if (opValEl) opValEl.textContent = `${Math.round(Number(opSlider.value) || 0)}%`;
    });
    opSlider?.addEventListener('change', () => {
      clearTimeout(_indivSliderDebounce);
      const v = Math.max(0, Math.min(100, Math.round(Number(opSlider.value) || 0)));
      _indivApplyPatch({ action: 'update', background_opacity: v });
    });

    rootEl?.querySelectorAll('[data-role-swatch]').forEach(btn => {
      btn.addEventListener('click', () => {
        const rk = btn.dataset.roleKey;
        const hx = btn.dataset.roleSwatch;
        if (rk && hx) _indivApplyPatch({ action: 'update', [rk]: hx });
      });
    });

    rootEl?.querySelectorAll('[data-role-picker]').forEach(picker => {
      picker.addEventListener('change', () => {
        const rk = picker.dataset.rolePicker;
        const v = String(picker.value || '').toUpperCase();
        if (rk && /^#[0-9A-F]{6}$/.test(v)) {
          const hexInp = rootEl.querySelector(`[data-role-hex="${rk}"]`);
          if (hexInp) hexInp.value = v;
          _indivApplyPatch({ action: 'update', [rk]: v });
        }
      });
    });

    rootEl?.querySelectorAll('[data-role-hex]').forEach(hexInp => {
      const rk = hexInp.dataset.roleHex;
      const prevHex = roleColors[rk] || '#FFFFFF';
      const commitRoleHex = () => {
        let v = String(hexInp.value || '').trim().toUpperCase();
        if (v && !v.startsWith('#')) v = '#' + v;
        if (/^#[0-9A-F]{3}$/.test(v)) {
          v = '#' + v[1] + v[1] + v[2] + v[2] + v[3] + v[3];
        }
        if (/^#[0-9A-F]{6}$/.test(v)) {
          hexInp.value = v;
          const picker = rootEl.querySelector(`[data-role-picker="${rk}"]`);
          if (picker) picker.value = v;
          if (v !== prevHex) _indivApplyPatch({ action: 'update', [rk]: v });
        } else {
          hexInp.value = prevHex;
        }
      };
      hexInp.addEventListener('change', commitRoleHex);
      hexInp.addEventListener('keydown', ev => {
        if (ev.key === 'Enter') {
          ev.preventDefault();
          commitRoleHex();
        }
      });
    });

    document.getElementById('mg-indiv-reset')?.addEventListener('click', () => {
      _indivApplyPatch({ action: 'reset' });
    });

    _indivLoadPreview(seq, initT, false);
  }

  document.addEventListener('keydown', ev => {
    if (!_indivActiveSeqId) return;
    const tag = (ev.target && ev.target.tagName) ? ev.target.tagName.toLowerCase() : '';
    if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
    if ((ev.ctrlKey || ev.metaKey) && !ev.shiftKey && ev.key.toLowerCase() === 'z') {
      ev.preventDefault();
      _indivApplyPatch({ action: 'undo' });
    }
  });

  window.mgRenderTrack = function () {
    const settings = (typeof P !== 'undefined' && P?.motion_graphics) || {};
    const cats = settings.categories || {};
    const seqs = settings.enabled
      ? (settings.sequences || []).filter(s => s.enabled !== false && cats[s.template] !== false)
      : [];
    const visible = typeof P !== 'undefined' && P?.edit_mode === 'documentary' && !!settings.enabled;
    const track = document.getElementById('mg-timeline-track');
    const label = document.getElementById('mg-timeline-label');
    if (!track || !label) return;
    track.hidden = label.hidden = !visible;
    const entries = visible ? seqs.map(s => liveAsset(s, settings, P.id)) : [];
    const zoom = typeof timelineZoom !== 'undefined' ? timelineZoom : 12;
    const key = JSON.stringify([P?.id, visible, zoom, seqs, entries, _indivActiveSeqId]);
    if (key === trackKey) return;
    trackKey = key;
    track.replaceChildren();
    seqs.forEach((s, i) => {
      if (!visible) return;
      const b = document.createElement('button');
      b.type = 'button';
      b.dataset.mgId = s.id;
      b.className = 'mg-timeline-clip'
        + (s.placement === 'overlay' ? ' mg-label-clip' : '')
        + (s.id === _indivActiveSeqId ? ' is-selected' : '');
      b.style.left = s.start_s * zoom + 'px';
      b.style.width = Math.max(4, (s.end_s - s.start_s) * zoom - 1) + 'px';
      const status = entries[i].error ? 'Preview failed' : entries[i].url ? 'Ready' : 'Rendering…';
      const ttl = s.title || s.content?.title || s.content?.subject || s.content?.corridor || s.content?.court || s.content?.headline || s.content?.speaker || s.template.replace(/_/g, ' ');
      b.textContent = 'MG' + String(i + 1).padStart(2, '0') + ' · ' + ttl;
      b.title = b.textContent + ' | ' + s.start_s.toFixed(2) + '–' + s.end_s.toFixed(2) + 's | ' + status;
      b.onclick = e => {
        e.stopPropagation();
        window.mgOpenIndividualInspector(s.id);
      };
      track.append(b);
    });
  };

  window.mgSyncMonitor = function (t, playing, kind, alreadyBurnedIn = false) {
    activeMonitorState = { t, playing: !!playing, kind: kind || 'narration', alreadyBurnedIn: !!alreadyBurnedIn };
    _indivSyncWithMainPlayhead(t, !!playing);
    const video = document.getElementById('mg-program-video');
    if (!video) return;
    if (alreadyBurnedIn) {
      video.style.display = 'none';
      if (!video.paused) video.pause();
      return;
    }
    const settings = (typeof P !== 'undefined' && P?.motion_graphics) || {};
    const seq = _activeMonitorSeq(t, kind || 'narration');
    const entry = seq ? liveAsset(seq, settings, P.id) : null;
    if (!seq || !entry?.url) {
      video.style.display = 'none';
      if (!video.paused) video.pause();
      return;
    }
    const isTransparent = (seq.style?.background === 'footage') || (seq.look?.background === 'footage') || seq.placement === 'overlay';
    video.style.background = isTransparent ? 'transparent' : '#000';
    video.muted = typeof editorMuted !== 'undefined' ? !!editorMuted : true;

    const syncLocalFrame = () => {
      const cur = _activeMonitorSeq(activeMonitorState.t, activeMonitorState.kind);
      if (!cur || cur.id !== seq.id) return;
      const loc = Math.max(0, Math.min((cur.end_s - cur.start_s) - 0.02, activeMonitorState.t - cur.start_s));
      if (video.readyState >= 1 && Math.abs(video.currentTime - loc) > (activeMonitorState.playing ? 0.09 : 0.02)) {
        try { video.currentTime = loc; } catch (_) { /* seek pending */ }
      }
      if (video.readyState >= 1) {
        video.style.display = 'block';
      }
    };

    if (liveKey !== entry.url) {
      liveKey = entry.url;
      video.src = entry.url;
      video.onloadedmetadata = syncLocalFrame;
      video.oncanplay = syncLocalFrame;
      video.onloadeddata = () => {
        syncLocalFrame();
        video.style.display = 'block';
      };
      video.onseeked = () => {
        if (_activeMonitorSeq(activeMonitorState.t, activeMonitorState.kind)?.id === seq.id) {
          video.style.display = 'block';
        }
      };
      video.load();
    } else {
      syncLocalFrame();
    }

    const local = Math.max(0, t - seq.start_s);
    if (playing) {
      const fade = Math.min(0.12, (seq.end_s - seq.start_s) / 10);
      video.style.opacity = String(Math.max(0.05, Math.min(1, (local + 0.04) / Math.max(0.01, fade), (seq.end_s - t + 0.04) / Math.max(0.01, fade))));
    } else {
      video.style.opacity = '1';
    }
    if (playing && video.paused) video.play().catch(() => { video.muted = true; video.play().catch(() => {}); });
    else if (!playing && !video.paused) video.pause();
  };

  // ---------- Helpers ----------

  function _formatTime(s) {
    s = Math.max(0, Math.floor(Number(s) || 0));
    const m = Math.floor(s / 60);
    const sec = s % 60;
    return m + ':' + String(sec).padStart(2, '0');
  }

  function _formatTimePrecise(s) {
    s = Math.max(0, Number(s) || 0);
    const m = Math.floor(s / 60);
    const sec = (s - m * 60).toFixed(1).padStart(4, '0');
    return m + ':' + sec;
  }

  function _escape(s) {
    return String(s ?? '').replace(/[&<>"']/g, c => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[c]));
  }

  function _toast(msg) {
    if (window.showToast) window.showToast(msg);
    else {
      const box = document.getElementById('mg-analysis-box');
      if (box) box.innerHTML = '<div class="mg-status warn">' + _escape(msg) + '</div>';
    }
  }
})();
