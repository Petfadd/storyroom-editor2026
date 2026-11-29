/* Storyroom Editor — SFX Library & Colour Filters frontend module.
 *
 * Left-pane SFX & Filters browsers, single-sound independent preview player,
 * drag-and-drop onto #sfx-track, magnetic snapping to cuts/MG keyframes/name
 * labels/CTA/transitions, live timeline SFX playback sync, and right-sidebar
 * Filter & SFX inspectors.
 *
 * Permanent built-in SFX library:
 *   - Single scrollable library with name, duration, waveform, play/stop,
 *     favourite, add-to-timeline, search bar, filters (All/Built-in/Uploaded/Favourites)
 *   - Download button: restores complete built-in collection on clean install,
 *     skips valid, repairs corrupted, progress display, retry
 *   - Upload button: WAV/MP3/M4A/AAC/FLAC/OGG, multi-file, register with
 *     filenames/durations/waveforms, rename/favourite/preview/remove/reuse
 *   - Timeline integration: preview, drag to timeline, position, volume,
 *     trim, fade in/out, duplicate, replace, mute, remove; sync with motion
 *     graphics/transitions/name labels
 *   - Connect manual SFX library and automatic cinematic SFX engine to same
 *     underlying assets
 */
(function () {
  'use strict';

  // ---------- Shared state ----------
  const state = {
    projectId: null,
    sfxSounds: [],        // all library sounds (from /api/sfx/library)
    sfxCategory: 'All',   // current filter category
    sfxQuery: '',         // current search query
    sfxSort: 'default',   // optional ordering of the one flat list
    sfxExcluded: [],      // mixes refused by the library and why (for the status panel)
    sfxPackVersion: 2,
    filterList: [],       // all colour filters (from /api/projects/<pid>/filters)
    globalFilter: null,   // project-wide color filter
    previewAudio: null,   // single-sound independent preview <audio>
    previewSoundId: null, // currently previewing sound id
    draggingSFX: null,    // {sound_id, name, ...} being dragged
    sfxClips: [],         // clips on #sfx-track: {id, sound_id, name, start_s, duration_s, ...}
    sfxOverrides: {},     // per-cue mute/level choices; must survive manual clip edits
    playheadTime: 0,      // current timeline playhead seconds
    isPlaying: false,
    rafId: null,
    packDownloading: false,
  };

  // ---------- Helpers ----------
  function toast(msg, kind) {
    const el = document.getElementById('toast');
    if (el) {
      el.textContent = msg || '';
      el.className = kind === 'error' ? 'toast toast-error' : (kind === 'warn' ? 'toast toast-warn' : 'toast');
      el.hidden = false;
      setTimeout(() => { el.hidden = true; }, 3000);
    }
  }

  async function api(path, opts = {}) {
    const headers = {};
    if (opts.body && typeof opts.body === 'object' && !(opts.body instanceof FormData)) {
      headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(opts.body);
    }
    const res = await fetch(path, { headers, ...opts });
    if (!res.ok) {
      let detail = res.statusText;
      try { detail = (await res.json()).error || detail; } catch (_) {}
      throw new Error(detail || 'Request failed');
    }
    if (res.status === 204) return null;
    const ct = res.headers.get('content-type') || '';
    if (ct.includes('application/json')) return res.json();
    return res.text();
  }

  // The recorded origin is a full sentence (which engine recipe rendered the sound, which
// stem file and window it was isolated from). The row needs a readable summary, so this
// states the same fact in a few words and the untouched sentence stays in the hover
// title. Truncating the prose produced fragments like "storyroom_kit/sfxlib.p…", which
// tells a reviewer nothing.
function shortOrigin(full) {
  const text = String(full || '').trim();
  if (!text) return '';
  let m = text.match(/recipe\s+"([^"]+)"/i);
  if (m) return 'Approved engine · ' + m[1];
  m = text.match(/_synth_editorial_accent\(\s*"([^"]+)"\s*\)/i);
  if (m) return 'Editorial accent · ' + m[1];
  m = text.match(/isolated from\s+([^\s(]+)\s*\(([\d.]+)/i);
  if (m) return 'Isolated from ' + m[1] + ' @ ' + m[2] + 's';
  m = text.match(/^Rendered by the approved engine(?::\s*([^.]+))?/i);
  if (m) return 'Approved engine' + (m[1] ? ' · ' + m[1].trim() : '');
  const clause = (text.split(/(?:\. |\u2014 )/)[0] || '').replace(/\.$/, '');
  return clause.length > 72 ? clause.slice(0, 69).replace(/[\s,(]+$/, '') + '…' : clause;
}

function escHtml(t) {
    const d = document.createElement('div');
    d.textContent = t == null ? '' : t;
    return d.innerHTML;
  }

  // ---------- Preview audio (single-sound, independent) ----------
  function ensurePreviewAudio() {
    if (!state.previewAudio) {
      state.previewAudio = new Audio();
      state.previewAudio.preload = 'auto';
      state.previewAudio.onended = () => {
        state.previewSoundId = null;
        updateSfxPreviewUI();
      };
    }
    return state.previewAudio;
  }

  function stopPreview() {
    if (state.previewAudio) {
      state.previewAudio.pause();
      state.previewAudio.src = '';
      state.previewAudio.load();
    }
    state.previewSoundId = null;
    updateSfxPreviewUI();
  }

  function updateSfxPreviewUI() {
    document.querySelectorAll('.sfx-item').forEach(el => {
      const playing = el.dataset.sfxId === state.previewSoundId;
      el.classList.toggle('is-playing', playing);
      const btn = el.querySelector('.sfx-item-play');
      if (btn) btn.textContent = playing ? '⏸' : '▶';
    });
    document.querySelectorAll('.sfx-track-clip').forEach(el => {
      const playing = el.dataset.clipId && state.previewSoundId && el.dataset.clipSoundId === state.previewSoundId;
      el.classList.toggle('is-playing', playing);
    });
  }

  function playSound(sfxId, el) {
    stopPreview();
    const sound = state.sfxSounds.find(s => s.id === sfxId);
    if (!sound) return;
    const audio = ensurePreviewAudio();
    state.previewSoundId = sfxId;
    updateSfxPreviewUI();
    try {
      audio.src = `/api/sfx/stream/${encodeURIComponent(sfxId)}`;
      audio.play().catch(() => {});
    } catch (e) {
      console.error('SFX preview failed', e);
      state.previewSoundId = null;
      updateSfxPreviewUI();
    }
  }

  // ---------- SFX pack download / repair ----------
  function showPackProgress(show) {
    const el = document.getElementById('sfx-pack-progress');
    if (el) el.hidden = !show;
    const btn = document.getElementById('sfx-download-btn');
    if (btn) { btn.disabled = show; btn.textContent = show ? 'Restoring…' : '⬇ Restore Library'; }
  }

  function setPackProgress(done, total, label) {
    const bar = document.querySelector('.sfx-pack-progress-fill');
    const text = document.getElementById('sfx-pack-progress-text');
    if (bar) {
      const pct = total ? Math.round((done / total) * 100) : 0;
      bar.style.width = pct + '%';
    }
    if (text) text.textContent = label || `${done} / ${total}`;
  }

  async function downloadRepairPack() {
    if (state.packDownloading) return;
    state.packDownloading = true;
    showPackProgress(true);
    setPackProgress(0, 0, 'Checking the installed pack…');
    try {
      const res = await api('/api/sfx/pack/download-repair', { method: 'POST', body: {} });
      const failed = (res.failed || []).length;
      setPackProgress((res.already_valid || 0) + (res.restored || 0), res.total_entries || 0, 'Done');
      if (res.error) {
        // Honest failure: no synthesis fallback, no checksum rewrites.
        toast('Restore could not finish: ' + res.error, 'error');
      } else {
        const from = res.source ? ` from the ${res.source}` : '';
        const msg = `Pack v${res.manifest_version || 2}${from}: ${res.already_valid} already correct, ` +
          `${res.restored} restored${failed ? ', ' + failed + ' still failing' : ''}`;
        toast(msg, failed ? 'warn' : '');
      }
      await renderSfxPane();
    } catch (e) {
      toast('Library restore failed: ' + e.message, 'error');
    } finally {
      state.packDownloading = false;
      setTimeout(() => showPackProgress(false), 800);
    }
  }

  async function showPackStatus() {
    try {
      const st = await api('/api/sfx/pack/status');
      const problems = Object.keys(st.problems || {}).length;
      const lines = [
        `Pack v${st.pack_version} · reference manifest v${st.reference_manifest_version}`,
        `${st.integrity_ok}/${st.total_entries} files match their approved checksums` +
          (problems ? ` · ${problems} need restoring` : ''),
        st.offline_available ? 'Official pack is bundled: restore works offline.'
          : 'Official pack is not bundled: restore will download it from ' + st.release_url,
      ];
      const ex = (state.sfxExcluded || []);
      if (ex.length) lines.push(`${ex.length} complete mixes are excluded from this list: ` +
        ex.map(e => e.name).join(', '));
      toast(lines.join(' — '), problems ? 'warn' : '');
    } catch (e) {
      toast('Could not read pack status: ' + e.message, 'error');
    }
  }

  // ---------- Favourite toggle (built-in + custom) ----------
  async function toggleFavorite(sfxId) {
    const sound = state.sfxSounds.find(s => s.id === sfxId);
    if (!sound) return;
    const want = !sound.favourite;
    try {
      await api(`/api/sfx/favourite/${encodeURIComponent(sfxId)}`, {
        method: 'POST', body: { favourite: want },
      });
      await renderSfxPane();
    } catch (e) {
      toast('Failed to toggle favourite: ' + e.message, 'error');
    }
  }

  // ---------- SFX library pane ----------
  async function renderSfxPane() {
    const listEl = document.getElementById('sfx-list');
    const emptyEl = document.getElementById('sfx-empty');
    if (!listEl) return;

    try {
      const data = await api('/api/sfx/library');
      state.sfxSounds = data.sounds || [];
      state.sfxExcluded = data.excluded_from_library || [];
      state.sfxPackVersion = data.pack_version || 2;
    } catch (e) {
      toast('Could not load SFX library: ' + e.message, 'error');
      return;
    }

    renderSfxList(listEl, emptyEl);
  }

  function renderSfxList(listEl, emptyEl) {
    listEl.innerHTML = '';
    const cat = state.sfxCategory;
    const q = state.sfxQuery;
    let filtered = state.sfxSounds;
    if (cat === 'Favourites') filtered = filtered.filter(s => s.favourite);
    else if (cat === 'Built-in') filtered = filtered.filter(s => s.built_in);
    else if (cat === 'Uploaded') filtered = filtered.filter(s => !s.built_in);
    else if (cat && cat !== 'All') filtered = filtered.filter(s => s.category === cat || s.origin.includes(cat));
    if (q) filtered = filtered.filter(s =>
      (s.name || '').toLowerCase().includes(q) ||
      (s.category || '').toLowerCase().includes(q) ||
      (s.origin || '').toLowerCase().includes(q) ||
      (s.provenance_label || '').toLowerCase().includes(q) ||
      (s.source_file || '').toLowerCase().includes(q)
    );
    // One continuous list: optional sort only, never folders or collapsible groups.
    if (state.sfxSort === 'name') filtered = filtered.slice().sort((a, b) => (a.name || '').localeCompare(b.name || ''));
    else if (state.sfxSort === 'duration') filtered = filtered.slice().sort((a, b) => (a.duration_s || 0) - (b.duration_s || 0));

    if (filtered.length === 0) {
      listEl.hidden = true;
      emptyEl.hidden = false;
      return;
    }
    listEl.hidden = false;
    emptyEl.hidden = true;

    for (const s of filtered) {
      const item = document.createElement('div');
      item.className = 'sfx-item' + (s.favourite ? ' is-selected' : '');
      item.dataset.sfxId = s.id;
      item.dataset.sfxName = s.name || '';
      item.dataset.sfxDur = s.duration_s || 0;
      item.draggable = true;

      const bars = (s.waveform || [0.35] * 24).map(v => {
        const h = Math.max(2, Math.round(v * 20));
        return `<div class="sfx-wave-bar" style="height:${h}px;opacity:${Math.max(0.4, Math.min(1, v))}"></div>`;
      }).join('');

      const isBuiltIn = s.built_in;
      const provenance = s.provenance_label || (s.custom ? 'User import' : '');
      // A one-line origin: the full recorded sentence (engine recipe, stem file and
      // timestamps) is kept intact as the hover title, and its first clause is what the
      // row shows. Printing the whole paragraph in a 9 px clipped line showed the
      // reviewer a sentence fragment instead of where the sound came from.
      const originFull = String(s.origin || '');
      const originShort = shortOrigin(originFull);
      const integrity = s.missing ? ' · missing — Restore Library'
        : (s.verified === false ? ' · checksum mismatch — Restore Library' : '');
      item.innerHTML =
        `<div class="sfx-item-wave">${bars}</div>` +
        `<div style="flex:1;min-width:0">` +
        `<div style="font-weight:650;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${escHtml(s.name || '')}</div>` +
        `<div style="font-size:9px;color:#93a3ba;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${escHtml(s.category || '')}${provenance ? ' · ' + escHtml(provenance) : ''}` +
        `${s.duration_s ? ' · ' + Number(s.duration_s).toFixed(2) + 's' : ''}${escHtml(integrity)}</div>` +
        (originShort ? `<div style="font-size:9px;color:#6f7f95;white-space:nowrap;overflow:hidden;text-overflow:ellipsis" title="${escHtml(originFull)}">${escHtml(originShort)}</div>` : '') +
        `</div>` +
        `<div class="sfx-item-actions">` +
        `<button type="button" class="sfx-item-play" title="Preview" onclick="event.stopPropagation();sfxFilters.playSound('${escHtml(s.id)}',this.closest('.sfx-item'))">▶</button>` +
        `<button type="button" class="sfx-item-fav ${s.favourite ? 'is-on' : ''}" title="${s.favourite ? 'Unfavourite' : 'Favourite'}" onclick="event.stopPropagation();sfxFilters.toggleFavorite('${escHtml(s.id)}')">${s.favourite ? '★' : '☆'}</button>` +
        `<button type="button" class="sfx-item-add" title="Add to timeline" onclick="event.stopPropagation();sfxFilters.addSfxToTimeline('${escHtml(s.id)}', '${escHtml(s.name)}', ${parseFloat(s.duration_s) || 0.5})">+</button>` +
        `</div>` +
        `<span class="sfx-item-badge ${s.custom ? 'custom' : ''} ${isBuiltIn ? 'builtin' : ''}" title="${escHtml(provenance)}">${s.missing ? 'Missing' : escHtml(provenance || (isBuiltIn ? 'Built-in' : 'Custom'))}</span>`;

      item.onclick = () => {
        if (state.previewSoundId === s.id) { stopPreview(); return; }
        playSound(s.id, item);
      };

      item.ondragstart = (ev) => {
        state.draggingSFX = { sound_id: s.id, name: s.name, duration_s: s.duration_s };
        ev.dataTransfer.setData('text/plain', JSON.stringify(state.draggingSFX));
        ev.dataTransfer.effectAllowed = 'move';
        item.classList.add('is-dragging');
      };
      item.ondragend = () => {
        item.classList.remove('is-dragging');
        state.draggingSFX = null;
        document.querySelectorAll('.sfx-track-dropzone').forEach(z => z.classList.remove('is-dragover'));
      };

      listEl.appendChild(item);
    }
  }

  // Add a sound from library directly to timeline at playhead position (or 0)
  async function addSfxToTimeline(soundId, name, duration) {
    if (!state.projectId) { toast('Open a project first.'); return; }
    const start = state.playheadTime || 0;
    const clip = {
      id: 'manual:' + Math.random().toString(36).slice(2),
      sound_id: soundId,
      name: name || soundId,
      start_s: start,
      duration_s: Math.max(0.1, duration || 0.5),
      gain_db: 0,
      fade_in_s: 0,
      fade_out_s: 0,
      muted: false,
      manual: true,
    };
    state.sfxClips.push(clip);
    await saveProjectSfx();
    await renderSfxTrack();
    toast('SFX added to timeline.');
  }

  window.sfxFilters = {
    renderSfxPane,
    searchSounds(q) { state.sfxQuery = q; renderSfxList(document.getElementById('sfx-list'), document.getElementById('sfx-empty')); },
    setSort(kind) { state.sfxSort = kind || 'default'; renderSfxList(document.getElementById('sfx-list'), document.getElementById('sfx-empty')); },
    showPackStatus,
    downloadRepairPack,
    setCategory(cat) {
      state.sfxCategory = cat;
      document.querySelectorAll('.sfx-chip').forEach(c => c.classList.toggle('is-on', c.dataset.cat === cat));
      renderSfxList(document.getElementById('sfx-list'), document.getElementById('sfx-empty'));
    },
    playSound,
    stopPreview,
    toggleFavorite,
    addSfxToTimeline,
    async downloadRepairPack() { await downloadRepairPack(); },
    async uploadCustomSfx(files) {
      if (!state.projectId) { toast('Open a project first.'); return; }
      const form = new FormData();
      for (const f of files) form.append('file', f);
      form.append('category', state.sfxCategory === 'Uploaded' ? 'Uploaded' : 'Imported');
      try {
        await api(`/api/sfx/custom/upload`, { method: 'POST', body: form });
        toast('SFX uploaded.');
        await renderSfxPane();
      } catch (e) { toast('Upload failed: ' + e.message, 'error'); }
    },
  };

  // ---------- Filters pane ----------
  async function renderFiltersPane() {
    if (!state.projectId) { toast('Open a project first.'); return; }
    const listEl = document.getElementById('filters-list');
    const emptyEl = document.getElementById('filters-empty');
    if (!listEl) return;

    try {
      const data = await api(`/api/projects/${encodeURIComponent(state.projectId)}/filters`);
      state.filterList = data.filters || [];
      state.globalFilter = data.global || null;
    } catch (e) {
      toast('Could not load filters: ' + e.message, 'error');
      return;
    }

    renderFiltersList(listEl, emptyEl);
  }

  function renderFiltersList(listEl, emptyEl) {
    listEl.innerHTML = '';
    const q = state.sfxQuery;
    let filtered = state.filterList;
    if (q) filtered = filtered.filter(f =>
      (f.name || '').toLowerCase().includes(q) ||
      (f.category || '').toLowerCase().includes(q)
    );

    if (filtered.length === 0) {
      listEl.hidden = true; emptyEl.hidden = false; return;
    }
    listEl.hidden = false; emptyEl.hidden = true;

    for (const f of filtered) {
      const item = document.createElement('div');
      item.className = 'filter-item';
      const gf = state.globalFilter;
      const isActive = gf && gf.id === f.id;
      if (isActive) item.classList.add('is-selected');

      const prev = f.svg_preview || { matrix: [1,0,0,0,0,0,1,0,0,0,0,0,1,0,0,0,0,0,1,0], r_table: [], g_table: [], b_table: [] };
      const rVals = (prev.r_table || []).join(' ');
      const gVals = (prev.g_table || []).join(' ');
      const bVals = (prev.b_table || []).join(' ');

      item.innerHTML =
        `<div class="filter-item-preview" style="background:url('data:image/svg+xml;utf8,<svg xmlns=%22http://www.w3.org/2000/svg%22 width=%2232%22 height=%2218%22><filter id=%22x%22><feColorMatrix type=%22matrix%22 values=%22${encodeURIComponent(prev.matrix.join(' '))}%22/><feComponentTransfer><feFuncR type=%22table%22 tableValues=%22${encodeURIComponent(rVals)}%22/><feFuncG type=%22table%22 tableValues=%22${encodeURIComponent(gVals)}%22/><feFuncB type=%22table%22 tableValues=%22${encodeURIComponent(bVals)}%22/></feComponentTransfer></filter></svg>')#x;background-size:cover"></div>` +
        `<div style="flex:1;min-width:0">` +
        `<div style="font-weight:650;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${escHtml(f.name || '')}</div>` +
        `<div style="font-size:9px;color:#93a3ba">${escHtml(f.category || '')} · ${f.custom ? 'Custom .cube LUT' : 'Built-in'}</div>` +
        `</div>` +
        `<button type="button" class="filter-item-apply" onclick="event.stopPropagation();sfxFilters.applyFilterToScenes('${escHtml(f.id)}', 100)">Apply</button>`;

      item.onclick = () => {
        if (state.globalFilter && state.globalFilter.id === f.id) {
          sfxFilters.resetProjectFilter();
          return;
        }
        sfxFilters.applyFilterToScenes(f.id, 100);
      };

      listEl.appendChild(item);
    }
  }

  Object.assign(window.sfxFilters, {
    renderFiltersPane,
    searchFilters(q) { state.sfxQuery = q; renderFiltersList(document.getElementById('filters-list'), document.getElementById('sfx-empty')); },
    async importCustomCube(files) {
      if (!state.projectId) { toast('Open a project first.'); return; }
      if (!files || !files.length) return;
      const form = new FormData();
      form.append('file', files[0]);
      try {
        const entry = await api(`/api/projects/${encodeURIComponent(state.projectId)}/filters/import`, { method: 'POST', body: form });
        toast('LUT imported: ' + escHtml(entry.name));
        await renderFiltersPane();
      } catch (e) { toast('Import failed: ' + e.message, 'error'); }
    },
    async applyFilterToScenes(filterId, intensity = 100, sceneIds = null) {
      if (!state.projectId) return;
      try {
        await api(`/api/projects/${encodeURIComponent(state.projectId)}/filters/apply`, {
          method: 'POST',
          body: { mode: 'project', filter: { id: filterId, intensity }, apply_to_overlays: false },
        });
        await renderFiltersPane();
        if (typeof window.refreshProject === 'function') window.refreshProject();
        toast('Filter applied.');
      } catch (e) { toast('Apply failed: ' + e.message, 'error'); }
    },
    async resetProjectFilter() {
      if (!state.projectId) return;
      try {
        await api(`/api/projects/${encodeURIComponent(state.projectId)}/filters/reset`, { method: 'POST', body: { mode: 'project' } });
        state.globalFilter = null;
        await renderFiltersPane();
        if (typeof window.refreshProject === 'function') window.refreshProject();
        toast('Filter reset.');
      } catch (e) { toast('Reset failed: ' + e.message, 'error'); }
    },
    applyLutMonitor(filterId, intensity = 100) {
      const f = state.filterList.find(x => x.id === filterId);
      if (!f) return;
      const prev = f.svg_preview || { matrix: [1,0,0,0,0,0,1,0,0,0,0,0,1,0,0,0,0,0,1,0], r_table: [], g_table: [], b_table: [] };
      const op = Math.max(0, Math.min(100, intensity)) / 100;
      const matrix = prev.matrix.map((v, i) => {
        const ident = [1,0,0,0,0, 0,1,0,0,0, 0,0,1,0,0, 0,0,0,1,0][i];
        return ident + (v - ident) * op;
      });
      const rVals = (prev.r_table || []).map(v => v * op + (1 - op) * (Math.floor(v * 16) / 16)).join(' ');
      const gVals = (prev.g_table || []).map(v => v * op + (1 - op) * (Math.floor(v * 16) / 16)).join(' ');
      const bVals = (prev.b_table || []).map(v => v * op + (1 - op) * (Math.floor(v * 16) / 16)).join(' ');
      const svg = document.getElementById('lut-monitor-svg');
      const filterEl = document.getElementById('lut-monitor-filter');
      if (!svg || !filterEl) return;
      filterEl.innerHTML =
        `<feColorMatrix type="matrix" values="${matrix.join(' ')}"/>` +
        `<feComponentTransfer>` +
        `<feFuncR type="table" tableValues="${rVals}"/>` +
        `<feFuncG type="table" tableValues="${gVals}"/>` +
        `<feFuncB type="table" tableValues="${bVals}"/>` +
        `</feComponentTransfer>`;
      const pm = document.getElementById('program-master');
      if (pm) pm.style.filter = `url(#lut-monitor-filter)`;
    },
    clearLutMonitor() {
      const pm = document.getElementById('program-master');
      if (pm) pm.style.filter = 'none';
    },
  });

  // ---------- SFX timeline track ----------
  function sfxTrackEl() { return document.getElementById('sfx-track'); }

  function timeToPx(t, pxPerSec) { return Math.round(t * pxPerSec); }
  function pxToTime(px, pxPerSec) { return px / pxPerSec; }

  // Magnetic snap: collect snap points from project
  async function getSnapPoints() {
    if (!state.projectId) return [];
    try {
      const data = await api(`/api/sfx/snap-points?pid=${encodeURIComponent(state.projectId)}`);
      return data.snap_points || [];
    } catch (e) { return []; }
  }

  function snapTime(t, snapPoints, threshold = 0.08) {
    let best = t, bestDist = threshold;
    for (const sp of snapPoints) {
      const d = Math.abs(sp.time_s - t);
      if (d < bestDist) { bestDist = d; best = sp.time_s; }
    }
    return best;
  }

  async function renderSfxTrack() {
    const el = sfxTrackEl();
    if (!el) return;
    if (!state.projectId) { el.innerHTML = ''; return; }

    try {
      const data = await api(`/api/sfx/timeline?pid=${encodeURIComponent(state.projectId)}`);
      state.sfxClips = (data.manual_clips || []).map(c => ({
        id: c.id || ('manual:' + Math.random().toString(36).slice(2)),
        sound_id: c.sound_id || c.file || '',
        name: c.name || c.sound_id || 'SFX',
        start_s: parseFloat(c.start_s || 0),
        duration_s: parseFloat(c.duration_s || 0.4),
        gain_db: parseFloat(c.gain_db || 0),
        fade_in_s: parseFloat(c.fade_in_s || 0),
        fade_out_s: parseFloat(c.fade_out_s || 0),
        muted: !!c.muted,
        manual: true,
      }));
      // Keep the per-cue choices we did not edit. Writing an empty map back would
      // silently turn every muted cue back on.
      state.sfxOverrides = data.auto_overrides || {};
    } catch (e) {
      state.sfxClips = [];
    }

    el.innerHTML = '';
    const rect = el.getBoundingClientRect();
    const duration = Math.max(10, ...state.sfxClips.map(c => c.start_s + c.duration_s), 10);
    const pxPerSec = Math.max(20, Math.min(200, (rect.width - 60) / duration));

    const snapPoints = await getSnapPoints();

    for (const c of state.sfxClips) {
      const clip = document.createElement('div');
      clip.className = 'sfx-track-clip' + (c.muted ? ' is-muted' : '');
      clip.dataset.clipId = c.id;
      clip.dataset.clipSoundId = c.sound_id || '';
      clip.dataset.startS = c.start_s;
      clip.dataset.durS = c.duration_s;
      clip.style.left = timeToPx(c.start_s, pxPerSec) + 'px';
      clip.style.width = Math.max(30, timeToPx(c.duration_s, pxPerSec)) + 'px';
      clip.title = `${escHtml(c.name)} · ${c.start_s.toFixed(2)}s · gain ${c.gain_db} dB`;

      const volLabel = c.muted ? 'muted' : (c.gain_db >= 0 ? `+${c.gain_db} dB` : `${c.gain_db} dB`);
      clip.innerHTML =
        `<span class="sfx-clip-name">${escHtml(c.name)}</span>` +
        `<span class="sfx-clip-dur">${c.duration_s.toFixed(2)}s</span>` +
        `<span class="sfx-clip-mute" title="Mute/unmute">${c.muted ? '🔇' : '🔊'}</span>` +
        `<span class="sfx-clip-vol" title="Volume">${volLabel}</span>` +
        `<span class="sfx-clip-actions">` +
        `<button class="sfx-clip-btn sfx-clip-dup" title="Duplicate" onclick="event.stopPropagation();sfxFilters.duplicateSfxClip('${escHtml(c.id)}')">⧉</button>` +
        `<button class="sfx-clip-btn sfx-clip-replace" title="Replace sound" onclick="event.stopPropagation();sfxFilters.replaceSfxClip('${escHtml(c.id)}')">🔄</button>` +
        `<button class="sfx-clip-btn sfx-clip-remove" title="Remove" onclick="event.stopPropagation();sfxFilters.removeSfxClip('${escHtml(c.id)}')">✕</button>` +
        `</span>`;

      // Mute toggle
      clip.querySelector('.sfx-clip-mute').onclick = (ev) => {
        ev.stopPropagation();
        c.muted = !c.muted;
        clip.classList.toggle('is-muted', c.muted);
        clip.querySelector('.sfx-clip-mute').textContent = c.muted ? '🔇' : '🔊';
        const volSpan = clip.querySelector('.sfx-clip-vol');
        if (volSpan) volSpan.textContent = c.muted ? 'muted' : (c.gain_db >= 0 ? `+${c.gain_db} dB` : `${c.gain_db} dB`);
        saveProjectSfx();
      };

      // Drag to reposition
      clip.onmousedown = (ev) => {
        if (ev.target.classList.contains('sfx-clip-btn') || ev.target.classList.contains('sfx-clip-mute')) return;
        ev.preventDefault();
        const startX = ev.clientX;
        const origStart = c.start_s;
        const move = (ev2) => {
          const dx = ev2.clientX - startX;
          let newStart = origStart + dx / pxPerSec;
          newStart = Math.max(0, newStart);
          newStart = snapTime(newStart, snapPoints);
          c.start_s = newStart;
          clip.style.left = timeToPx(c.start_s, pxPerSec) + 'px';
          clip.dataset.startS = c.start_s;
        };
        const up = () => {
          window.removeEventListener('mousemove', move);
          window.removeEventListener('mouseup', up);
          saveProjectSfx();
        };
        window.addEventListener('mousemove', move);
        window.addEventListener('mouseup', { once: true, listener: up });
      };

      el.appendChild(clip);
    }

    // Drop zone for dragging SFX from library
    el.ondragover = (ev) => { ev.preventDefault(); el.classList.add('is-dragover'); };
    el.ondragleave = () => { el.classList.remove('is-dragover'); };
    el.ondrop = async (ev) => {
      ev.preventDefault();
      el.classList.remove('is-dragover');
      let drag;
      try { drag = JSON.parse(ev.dataTransfer.getData('text/plain')); } catch (_) { return; }
      if (!drag || !drag.sound_id) return;
      const rect = el.getBoundingClientRect();
      const duration = Math.max(10, ...state.sfxClips.map(c => c.start_s + c.duration_s), drag.duration_s || 0.5, 10);
      const pxPerSec = Math.max(20, Math.min(200, (rect.width - 60) / duration));
      const x = ev.clientX - el.getBoundingClientRect().left;
      let t = pxToTime(x, pxPerSec);
      const snapPoints = await getSnapPoints();
      t = snapTime(t, snapPoints);
      const dur = Math.max(0.1, parseFloat(drag.duration_s) || 0.5);
      const clip = {
        id: 'manual:' + Math.random().toString(36).slice(2),
        sound_id: drag.sound_id,
        name: drag.name || drag.sound_id,
        start_s: t,
        duration_s: dur,
        gain_db: 0,
        fade_in_s: 0,
        fade_out_s: 0,
        muted: false,
        manual: true,
      };
      state.sfxClips.push(clip);
      await saveProjectSfx();
      await renderSfxTrack();
      toast('SFX added to timeline.');
    };
  }

  async function duplicateSfxClip(clipId) {
    const c = state.sfxClips.find(x => x.id === clipId);
    if (!c) return;
    const dup = { ...c, id: 'manual:' + Math.random().toString(36).slice(2), start_s: c.start_s + c.duration_s };
    state.sfxClips.push(dup);
    await saveProjectSfx();
    await renderSfxTrack();
    toast('SFX clip duplicated.');
  }

  async function replaceSfxClip(clipId) {
    const c = state.sfxClips.find(x => x.id === clipId);
    if (!c) return;
    const sound = state.sfxSounds.find(s => s.id === c.sound_id);
    const newId = prompt('Replace with sound ID (built-in or custom):', c.sound_id);
    if (!newId) return;
    const s = state.sfxSounds.find(x => x.id === newId);
    if (!s) { toast('Sound not found in library.', 'error'); return; }
    c.sound_id = newId;
    c.name = s.name || newId;
    c.duration_s = parseFloat(s.duration_s) || c.duration_s;
    await saveProjectSfx();
    await renderSfxTrack();
    toast('SFX clip replaced.');
  }

  async function removeSfxClip(clipId) {
    state.sfxClips = state.sfxClips.filter(x => x.id !== clipId);
    await saveProjectSfx();
    await renderSfxTrack();
    toast('SFX clip removed.');
  }

  async function saveProjectSfx() {
    if (!state.projectId) return;
    try {
      await api(`/api/sfx/timeline?pid=${encodeURIComponent(state.projectId)}`, {
        method: 'POST',
        body: { timeline: { auto_overrides: state.sfxOverrides || {}, manual_clips: state.sfxClips.map(c => ({
          id: c.id, sound_id: c.sound_id, name: c.name,
          start_s: c.start_s, duration_s: c.duration_s,
          gain_db: c.gain_db, fade_in_s: c.fade_in_s, fade_out_s: c.fade_out_s,
          muted: c.muted,
        })) } },
      });
    } catch (e) { console.error('Save SFX timeline failed', e); }
  }

  // ---------- Timeline playback sync ----------
  function setPlayheadTime(t) {
    state.playheadTime = t;
    const handle = document.getElementById('playhead-handle');
    const track = document.getElementById('ruler-track');
    if (!handle || !track) return;
    const rect = track.getBoundingClientRect();
    const durText = document.getElementById('timecode-total')?.textContent || '00:00:10:00';
    const parts = durText.split(':').map(Number);
    const dur = (parts[0] * 3600 + parts[1] * 60 + parts[2]) + parts[3] / 30;
    const pxPerSec = rect.width / Math.max(dur, 1);
    handle.style.left = Math.max(0, Math.min(rect.width, t * pxPerSec)) + 'px';

    document.querySelectorAll('.sfx-track-clip').forEach(clip => {
      const start = parseFloat(clip.dataset.startS || 0);
      const dur = parseFloat(clip.dataset.durS || 0);
      const playing = t >= start && t < start + dur;
      clip.classList.toggle('is-playing', playing);
    });
  }

  function startSfxPlaybackSync() {
    if (state.rafId) return;
    state.isPlaying = true;
    function tick() {
      if (!state.isPlaying) return;
      const audio = document.getElementById('program-narration') || document.getElementById('program-master');
      if (audio && audio.currentTime > 0) setPlayheadTime(audio.currentTime);
      state.rafId = requestAnimationFrame(tick);
    }
    tick();
  }

  function stopSfxPlaybackSync() {
    state.isPlaying = false;
    if (state.rafId) { cancelAnimationFrame(state.rafId); state.rafId = null; }
  }

  const origToggle = window.toggleEditorPlayback;
  if (origToggle) {
    window.toggleEditorPlayback = function () {
      const result = origToggle.apply(this, arguments);
      setTimeout(() => {
        const btn = document.getElementById('play-button');
        if (btn && btn.textContent.includes('⏸')) startSfxPlaybackSync();
        else stopSfxPlaybackSync();
      }, 50);
      return result;
    };
  }

  Object.assign(window.sfxFilters, {
    renderSfxTrack,
    saveProjectSfx,
    setPlayheadTime,
    startSfxPlaybackSync,
    stopSfxPlaybackSync,
    duplicateSfxClip,
    replaceSfxClip,
    removeSfxClip,
  });

  // ---------- Initialize on project load ----------
  const origRefresh = window.refreshProject;
  if (typeof origRefresh === 'function') {
    window.refreshProject = async function () {
      const result = await origRefresh.apply(this, arguments);
      const proj = document.getElementById('project-name')?.textContent;
      if (state.projectId && document.getElementById('left-pane-sfx') && !document.getElementById('left-pane-sfx').hidden) {
        await renderSfxPane();
        await renderSfxTrack();
      }
      if (state.projectId && document.getElementById('left-pane-filters') && !document.getElementById('left-pane-filters').hidden) {
        await renderFiltersPane();
      }
      return result;
    };
  }

  // Wire download button
  const dlBtn = document.getElementById('sfx-download-btn');
  if (dlBtn) {
    dlBtn.onclick = (ev) => { ev.preventDefault(); downloadRepairPack(); };
  }

})();
