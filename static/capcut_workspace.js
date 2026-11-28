/* CapCut-Style Left 4-Tab Resource Browser + Universal Direct PC Import +
   Context-Driven Right Sidebar Inspector + Live WebAudio Noise/Loudness Preview. */
(function () {
  'use strict';

  let leftTab = 'media'; // 'media' | 'sticker' | 'caption' | 'transition'
  let inspectorCtx = { kind: 'audio' }; // 'audio' | 'shot' | 'media' | 'sticker' | 'caption' | 'transition'
  let captionSubTab = 'cues'; // 'cues' | 'presets'
  let captionFilterQuery = '';
  let transitionCatFilter = 'all'; // 'all' | 'optical' | 'hook' | 'dissolve' | 'slide'
  let docTrDataCache = null;
  let docTrCachePid = '';

  const OPTICAL_KEYS = new Set([
    'push_blur_left', 'push_blur_right', 'zoom_push_in', 'zoom_pull_out',
    'focus_pull', 'film_flash', 'shutter_roll', 'dip_charcoal', 'split_dossier', 'hblur', 'zoomin', 'distance',
  ]);
  const HOOK_KEYS = new Set(['shutter_roll', 'film_flash', 'dip_charcoal', 'focus_pull', 'zoom_push_in', 'fadefast']);
  const DISSOLVE_KEYS = new Set(['cut', 'fade', 'fadefast', 'fadeslow', 'dissolve', 'fadeblack', 'fadewhite', 'fadegrays']);

  const AUDIO_BRIDGE_OPTIONS = [
    ['clean', 'Clean (No SFX)'],
    ['soft_whoosh', 'Soft Whoosh'],
    ['optical_air', 'Optical Air'],
    ['shutter_tick', 'Shutter Tick'],
    ['chapter_sub', 'Chapter Sub-Drop'],
    ['hook_pulse', 'Hook Pulse'],
  ];

  function esc(s) {
    return typeof E === 'function'
      ? E(s)
      : String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  function fmtSec(sec) {
    const n = Math.max(0, Number(sec) || 0);
    const m = Math.floor(n / 60);
    const s = (n % 60).toFixed(1).padStart(4, '0');
    return `${m}:${s}`;
  }

  function setInspectorChrome(heading, badge, showBack) {
    const h = document.getElementById('inspector-panel-heading');
    const b = document.getElementById('shot-number');
    const x = document.getElementById('inspector-close-ctx');
    if (h) h.textContent = heading;
    if (b) b.textContent = badge || '—';
    if (x) x.hidden = !showBack;
  }

  /* =========================================================================
   * 1. LEFT 4-TAB BROWSER (Media · Sticker · Caption · Transition — Inline!)
   * ========================================================================= */
  window.switchLeftBrowserTab = async function (tab) {
    if (!['media', 'sticker', 'caption', 'transition', 'sfx', 'filters', 'cta'].includes(tab)) tab = 'media';
    leftTab = tab;

    document.querySelectorAll('.capcut-left-tab').forEach(btn => {
      const on = btn.dataset.leftTab === tab;
      btn.classList.toggle('is-on', on);
      btn.setAttribute('aria-selected', String(on));
    });

    ['media', 'sticker', 'caption', 'transition', 'sfx', 'filters', 'cta'].forEach(k => {
      const pane = document.getElementById('left-pane-' + k);
      if (pane) pane.hidden = k !== tab;
    });

    // Close any legacy modals if open
    ['stickers-dialog', 'caption-dialog', 'transition-dialog'].forEach(id => {
      const dlg = document.getElementById(id);
      if (dlg?.open) dlg.close();
    });

    if (tab === 'media') {
      if (typeof renderMediaPool === 'function') renderMediaPool();
    } else if (tab === 'sticker') {
      await renderLeftStickerPane();
    } else if (tab === 'caption') {
      await renderLeftCaptionPane();
    } else if (tab === 'transition') {
      await renderLeftTransitionPane();
    } else if (tab === 'sfx') {
      if (typeof sfxFilters !== 'undefined' && typeof sfxFilters.renderSfxPane === 'function') await sfxFilters.renderSfxPane();
    } else if (tab === 'filters') {
      if (typeof sfxFilters !== 'undefined' && typeof sfxFilters.renderFiltersPane === 'function') await sfxFilters.renderFiltersPane();
    } else if (tab === 'cta') {
      await renderLeftCtaPane();
      window.setInspectorContext('cta');
    }
  };

  async function renderLeftCtaPane() {
    const pane = document.getElementById('left-pane-cta');
    const body = document.getElementById('cta-settings-body');
    const empty = document.getElementById('cta-empty');
    if (!pane) return;
    if (!P) {
      pane.hidden = false;
      body.hidden = true;
      empty.hidden = false;
      return;
    }
    pane.hidden = false;
    body.hidden = false;
    empty.hidden = true;
    body.innerHTML = typeof brandingPanelHTML === 'function' ? brandingPanelHTML() : '<p class="small">Watermark settings unavailable.</p>';
  }

  // Redirect legacy modal openers straight to the inline CapCut Left Browser!
  window.openStickers = function () {
    if (!P) { toast('Open a project first.'); return; }
    window.switchLeftBrowserTab('sticker');
  };

  window.openCaptionLibrary = function () {
    if (!P) { toast('Open a project first.'); return; }
    window.switchLeftBrowserTab('caption');
  };

  window.openTransitionLibrary = function (sceneId) {
    if (!P) { toast('Open a project first.'); return; }
    const targetId = sceneId || (typeof scenes === 'function' ? scenes()[sceneIndex]?.id : null) || null;
    if (targetId) {
      transitionTarget = targetId;
      window.setInspectorContext('transition', { sceneId: targetId });
    }
    window.switchLeftBrowserTab('transition');
    if (typeof renderInspector === 'function') renderInspector(true);
  };

  /* ---------- Left Tab 2: Inline Stickers ---------- */
  async function renderLeftStickerPane() {
    const pane = document.getElementById('left-pane-sticker');
    if (!pane) return;
    if (!P) {
      pane.innerHTML = '<div class="pool-empty"><strong>Open a project</strong><span>Open a production to browse stickers.</span></div>';
      return;
    }
    try {
      if (typeof loadStickerLibrary === 'function') await loadStickerLibrary();
    } catch (_) {}
    const groups = ['Subscribe', 'Arrows & shapes', 'Yours'];
    const curGroup = typeof stickerGroup === 'string' ? stickerGroup : 'Subscribe';
    const lib = Array.isArray(stickerLib) ? stickerLib : [];
    const rows = lib.filter(k => k.group === curGroup);
    const activeStickers = typeof stickerRows === 'function' ? stickerRows() : [];

    const tabsHTML = groups.map(g =>
      `<button type="button" class="pool-chip${g === curGroup ? ' is-on' : ''}" onclick="window.setInlineStickerGroup('${esc(g)}')">${esc(g)}</button>`
    ).join('');

    const uploadCard = `
      <label class="cc-inline-sticker cc-sticker-upload" title="Upload PNG/WebP sticker from your PC">
        <input type="file" accept="image/png,image/webp,image/jpeg,image/gif" hidden onchange="window.uploadInlineSticker(this)">
        <span class="cc-sticker-plus">+</span>
        <span class="cc-sticker-lbl">From PC</span>
      </label>`;

    const tilesHTML = rows.map(k => `
      <div class="cc-inline-sticker-wrap">
        <button type="button" class="cc-inline-sticker" onclick="window.pickInlineSticker('${esc(k.id)}')" title="Add ${esc(k.name)} at playhead">
          <img src="${esc(k.url)}" alt="${esc(k.name)}" loading="lazy">
          ${k.animation && k.animation !== 'static' ? '<em>Anim</em>' : ''}
          <span class="cc-sticker-lbl">${esc(k.name)}</span>
        </button>
        ${k.group === 'Yours' ? `<button type="button" class="cc-sticker-rm" onclick="deleteStickerUpload('${esc(k.id)}')" title="Delete">×</button>` : ''}
      </div>`).join('');

    const placedHTML = activeStickers.length ? `
      <div class="cc-left-subhead">On timeline (${activeStickers.length})</div>
      <div class="cc-placed-list">
        ${activeStickers.slice().sort((a, b) => a.start_s - b.start_s).map(r => {
          const kind = typeof stickerKind === 'function' ? stickerKind(r.sticker) : null;
          const on = typeof stickerSel !== 'undefined' && stickerSel === r.id;
          return `<button type="button" class="cc-placed-row${on ? ' is-on' : ''}" onclick="window.focusTimelineSticker('${esc(r.id)}')">
            <img src="${esc(kind?.url || '')}" alt="">
            <span>${esc(kind?.name || 'Sticker')}</span>
            <small>${fmtSec(r.start_s)}</small>
          </button>`;
        }).join('')}
      </div>` : '';

    pane.innerHTML = `
      <div class="pool-toolbar"><div class="pool-filter">${tabsHTML}</div></div>
      <div class="cc-left-scroll">
        <div class="cc-sticker-grid">${uploadCard}${tilesHTML}</div>
        ${placedHTML}
      </div>`;
  }

  window.setInlineStickerGroup = function (g) {
    stickerGroup = g;
    renderLeftStickerPane();
  };

  window.uploadInlineSticker = async function (input) {
    if (typeof uploadSticker === 'function') {
      await uploadSticker(input);
      renderLeftStickerPane();
    }
  };

  window.pickInlineSticker = async function (key) {
    if (!P) return;
    try {
      const at = Math.round((typeof stickerNow === 'function' ? stickerNow() : 0) * 1000) / 1000;
      const d = await api(`/api/projects/${P.id}/stickers`, 'POST', { sticker: key, start_s: at });
      const id = d.added_sticker;
      delete d.added_sticker;
      P = d;
      stickerSel = id;
      if (typeof updateStickers === 'function') updateStickers(at);
      await renderLeftStickerPane();
      window.setInspectorContext('sticker', { id });
      toast('Sticker placed at playhead.');
    } catch (e) {
      toast(e.message);
    }
  };

  window.focusTimelineSticker = function (id) {
    stickerSel = id;
    const s = typeof stickerById === 'function' ? stickerById(id) : null;
    if (s) {
      const t = s.start_s + Math.min(0.8, s.duration_s / 2);
      if (P?.edit_mode === 'documentary' && typeof docSeekTimeline === 'function') docSeekTimeline(t, false);
      else if (typeof seekEditor === 'function') seekEditor(t, false);
      if (typeof updateStickers === 'function') updateStickers(t);
    }
    renderLeftStickerPane();
    window.setInspectorContext('sticker', { id });
  };

  /* ---------- Left Tab 3: Inline Captions ---------- */
  async function ensureCaptionCat() {
    if (!P) return null;
    if (!captionCatalogue) {
      try { captionCatalogue = await api(`/api/captions?pid=${encodeURIComponent(P.id)}`); } catch (_) {}
    }
    if (typeof installCaptionFonts === 'function') installCaptionFonts();
    return captionCatalogue;
  }

  async function renderLeftCaptionPane() {
    const pane = document.getElementById('left-pane-caption');
    if (!pane) return;
    if (!P) {
      pane.innerHTML = '<div class="pool-empty"><strong>Open a project</strong><span>Open a production to view captions.</span></div>';
      return;
    }
    await ensureCaptionCat();
    const blocks = P?.srt?.blocks || [];
    const activeCueIdx = inspectorCtx.kind === 'caption' && Number.isInteger(inspectorCtx.index) ? inspectorCtx.index : -1;
    const selectedPreset = (typeof captionLook === 'function' ? captionLook()?.key : null) || captionCatalogue?.selected || 'documentary';

    let bodyHTML = '';
    if (captionSubTab === 'presets') {
      const presets = captionCatalogue?.presets || [];
      bodyHTML = `
        <div class="cc-caption-preset-grid">
          ${presets.map(p => `
            <button type="button" class="cc-cap-preset-card${p.key === selectedPreset ? ' is-on' : ''}" onclick="window.pickInlineCaptionPreset('${esc(p.key)}')">
              <span class="cc-cap-stage"><span style="${p.css};font-size:12px;padding:2px 6px;border-radius:4px">Sample ${p.highlight ? `<b style="color:${p.highlight}">911</b>` : 'text'}</span></span>
              <strong>${esc(p.label)}</strong>
              <small>${esc(p.detail || '')}</small>
            </button>`).join('')}
        </div>`;
    } else {
      if (!blocks.length) {
        bodyHTML = `
          <div class="pool-empty" style="margin-top:16px">
            <strong>No SRT captions yet</strong>
            <span>Import an .srt subtitle file straight from your PC.</span>
            <button type="button" class="button secondary" onclick="window.pickSpecificFromPC('srt')">+ Import SRT from PC</button>
          </div>`;
      } else {
        const q = captionFilterQuery.trim().toLowerCase();
        const filtered = blocks.map((b, i) => ({ b, i })).filter(({ b }) => !q || String(b.text || '').toLowerCase().includes(q));
        bodyHTML = `
          <div class="cc-search-wrap">
            <input type="search" class="cc-search-input" placeholder="Filter ${blocks.length} captions…" value="${esc(captionFilterQuery)}" oninput="window.filterInlineCaptions(this.value)">
          </div>
          <div class="cc-cue-list">
            ${filtered.map(({ b, i }) => {
              const startS = (Number(b.start_ms) || 0) / 1000;
              return `<button type="button" class="cc-cue-row${i === activeCueIdx ? ' is-on' : ''}" onclick="window.selectCaptionBlock(${i})">
                <span class="cc-cue-time">#${i + 1} · ${fmtSec(startS)}</span>
                <span class="cc-cue-txt">${esc(b.text)}</span>
              </button>`;
            }).join('')}
          </div>`;
      }
    }

    pane.innerHTML = `
      <div class="pool-toolbar">
        <div class="pool-filter">
          <button type="button" class="pool-chip${captionSubTab === 'cues' ? ' is-on' : ''}" onclick="window.setCaptionSubTab('cues')">All captions</button>
          <button type="button" class="pool-chip${captionSubTab === 'presets' ? ' is-on' : ''}" onclick="window.setCaptionSubTab('presets')">Styles</button>
        </div>
        <button type="button" class="pool-import" onclick="window.pickSpecificFromPC('srt')" title="Import or replace SRT file from PC">+ SRT</button>
      </div>
      <div class="cc-left-scroll">${bodyHTML}</div>`;
  }

  window.setCaptionSubTab = function (sub) {
    captionSubTab = sub;
    renderLeftCaptionPane();
    if (inspectorCtx.kind !== 'caption') {
      window.setInspectorContext('caption', { index: 0 });
    }
  };

  window.filterInlineCaptions = function (val) {
    captionFilterQuery = String(val || '');
    const listEl = document.querySelector('#left-pane-caption .cc-cue-list');
    if (!listEl || !P?.srt?.blocks) return;
    const q = captionFilterQuery.trim().toLowerCase();
    const activeCueIdx = inspectorCtx.kind === 'caption' && Number.isInteger(inspectorCtx.index) ? inspectorCtx.index : -1;
    listEl.innerHTML = P.srt.blocks
      .map((b, i) => ({ b, i }))
      .filter(({ b }) => !q || String(b.text || '').toLowerCase().includes(q))
      .map(({ b, i }) => `<button type="button" class="cc-cue-row${i === activeCueIdx ? ' is-on' : ''}" onclick="window.selectCaptionBlock(${i})">
        <span class="cc-cue-time">#${i + 1} · ${fmtSec((Number(b.start_ms) || 0) / 1000)}</span>
        <span class="cc-cue-txt">${esc(b.text)}</span>
      </button>`).join('');
  };

  window.pickInlineCaptionPreset = async function (key) {
    if (typeof chooseCaptionPreset === 'function') {
      await chooseCaptionPreset(key);
    }
    if (!editorCC && typeof setEditorCaptions === 'function') setEditorCaptions(true);
    await renderLeftCaptionPane();
    window.setInspectorContext('caption', { index: inspectorCtx.index ?? 0 });
  };

  window.selectCaptionBlock = function (index, explicitTimelineSec = null) {
    if (!P) return;
    window.mgCloseIndividualInspector?.(true);
    const blocks = P?.srt?.blocks || [];
    const idx = Math.max(0, Math.min(blocks.length - 1, Number(index) || 0));
    const b = blocks[idx];
    if (!editorCC && typeof setEditorCaptions === 'function') setEditorCaptions(true);
    if (b) {
      let targetS = explicitTimelineSec;
      if (targetS === null || targetS === undefined) {
        const rawS = (Number(b.start_ms) || 0) / 1000;
        if (P.edit_mode === 'documentary' && typeof docNarrationSpans === 'function') {
          const sp = docNarrationSpans(rawS, (Number(b.end_ms) || rawS * 1000 + 500) / 1000);
          targetS = sp.length ? sp[0].start + 0.04 : rawS;
        } else {
          targetS = rawS + 0.04;
        }
      }
      if (P.edit_mode === 'documentary' && typeof docSeekTimeline === 'function') docSeekTimeline(targetS, false);
      else if (typeof seekEditor === 'function') seekEditor(targetS, false);
    }
    window.setInspectorContext('caption', { index: idx });
    if (leftTab === 'caption') renderLeftCaptionPane();
  };

  /* ---------- Left Tab 4: Inline Transitions ---------- */
  function classifyTransitionKey(key) {
    if (HOOK_KEYS.has(key) && key !== 'fadefast') return 'hook';
    if (OPTICAL_KEYS.has(key)) return 'optical';
    if (DISSOLVE_KEYS.has(key)) return 'dissolve';
    return 'slide';
  }

  function resolveActiveCutScene() {
    const ss = typeof scenes === 'function' ? scenes() : [];
    if (!ss.length) return null;
    if (inspectorCtx.kind === 'transition' && inspectorCtx.sceneId) {
      const hit = ss.find(s => s.id === inspectorCtx.sceneId);
      if (hit) return hit;
    }
    if (typeof transitionTarget === 'string' && transitionTarget) {
      const hit = ss.find(s => s.id === transitionTarget);
      if (hit) return hit;
    }
    const idx = Math.min(Math.max(0, sceneIndex || 0), Math.max(0, ss.length - 2));
    return ss[idx] || ss[0];
  }

  async function renderLeftTransitionPane() {
    const pane = document.getElementById('left-pane-transition');
    if (!pane) return;
    if (!P) {
      pane.innerHTML = '<div class="pool-empty"><strong>Open a project</strong><span>Open a production to browse transitions.</span></div>';
      return;
    }
    if (typeof loadTransitionCatalogue === 'function') await loadTransitionCatalogue();
    if (P.edit_mode === 'documentary' && docTrCachePid !== P.id) {
      try {
        docTrDataCache = await api(`/api/projects/${P.id}/documentary-transitions`);
        docTrCachePid = P.id;
      } catch (_) {}
    }
    const catList = docTrDataCache?.catalogue?.transitions || transitionCatalogue?.transitions || [];
    const activeScene = resolveActiveCutScene();
    const curKey = activeScene?.transition || 'cut';

    const shown = catList.filter(t => {
      if (transitionCatFilter === 'all') return true;
      if (transitionCatFilter === 'hook') return HOOK_KEYS.has(t.key);
      if (transitionCatFilter === 'optical') return OPTICAL_KEYS.has(t.key);
      if (transitionCatFilter === 'dissolve') return DISSOLVE_KEYS.has(t.key);
      return classifyTransitionKey(t.key) === 'slide';
    });

    const ss = typeof scenes === 'function' ? scenes() : [];
    const sIdx = activeScene ? ss.indexOf(activeScene) : -1;
    const cutLabel = sIdx >= 0 && sIdx < ss.length - 1
      ? `Target: Shot ${sIdx + 1} → Shot ${sIdx + 2}`
      : (ss.length ? 'Select a shot boundary' : 'Build timeline to apply transitions');

    pane.innerHTML = `
      <div class="pool-toolbar">
        <button type="button" class="pool-import" onclick="window.autoDirectInlineTransitions()" title="Story-led automatic transitions across all cuts">✦ Auto-direct</button>
        <div class="pool-filter">
          ${[['all', 'All'], ['optical', 'Optical'], ['hook', 'Hooks'], ['dissolve', 'Fades'], ['slide', 'Motion']].map(([k, lbl]) =>
            `<button type="button" class="pool-chip${transitionCatFilter === k ? ' is-on' : ''}" onclick="window.setInlineTransitionFilter('${k}')">${lbl}</button>`
          ).join('')}
        </div>
      </div>
      <div class="cc-left-scroll">
        <div class="cc-tr-grid">
          ${shown.map(t => `
            <button type="button" class="cc-tr-card${t.key === curKey ? ' is-on' : ''}" onclick="window.pickInlineTransition('${esc(t.key)}')" title="${esc(t.detail || t.label)}">
              <span class="transition-preview t-${esc(t.key)}"><span></span></span>
              <strong>${esc(t.label)}</strong>
              <small>${esc(t.group || '')}</small>
            </button>`).join('')}
        </div>
      </div>`;
  }

  window.setInlineTransitionFilter = function (cat) {
    transitionCatFilter = cat;
    renderLeftTransitionPane();
  };

  window.autoDirectInlineTransitions = async function () {
    if (!P) return;
    try {
      if (P.edit_mode === 'documentary') {
        const res = await api(`/api/projects/${P.id}/documentary-transitions/auto`, 'POST', { style: 'cinematic' });
        if (res.project) P = res.project;
        docTrCachePid = '';
        if (typeof renderTimeline === 'function') renderTimeline();
        await renderLeftTransitionPane();
        const sc = resolveActiveCutScene();
        if (sc) window.setInspectorContext('transition', { sceneId: sc.id });
        toast('Story-led transitions & Opening Hook cuts applied.');
      } else if (typeof autoSuggestTransitions === 'function') {
        await autoSuggestTransitions();
        await renderLeftTransitionPane();
      }
    } catch (e) {
      toast(e.message);
    }
  };

  window.docTrAuto = async function (style = 'cinematic') {
    if (!P) return;
    try {
      const res = await api(`/api/projects/${P.id}/documentary-transitions/auto`, 'POST', { style });
      if (res.project) P = res.project;
      docTrCachePid = '';
      if (typeof renderTimeline === 'function') renderTimeline();
      await renderLeftTransitionPane();
      await renderInspector(true);
      const sc = resolveActiveCutScene();
      if (sc) window.setInspectorContext('transition', { sceneId: sc.id });
      toast('Story-led transitions & Opening Hook cuts applied.');
    } catch (e) {
      toast(e.message);
    }
  };

  window.pickInlineTransition = async function (key) {
    if (!P) return;
    const sc = resolveActiveCutScene();
    if (!sc) {
      toast('Build or select a timeline shot first.');
      return;
    }
    transitionTarget = sc.id;
    const frames = key === 'cut' ? 0 : (sc.transition_handle_frames || 14);
    try {
      if (P.edit_mode === 'documentary') {
        const ss = scenes();
        const cutIdx = ss.indexOf(sc);
        const res = await api(`/api/projects/${P.id}/documentary-transitions/regenerate`, 'POST', {
          cut_index: cutIdx,
          key,
          frames,
          audio: sc.transition_audio || (HOOK_KEYS.has(key) ? 'shutter_tick' : (OPTICAL_KEYS.has(key) ? 'optical_air' : 'clean')),
        });
        if (res.project) P = res.project;
        else {
          sc.transition = key;
          sc.transition_handle_frames = frames;
        }
        docTrackCache && (docTrackCache.videoKey = '');
        if (typeof renderTimeline === 'function') renderTimeline();
      } else if (typeof chooseTransition === 'function') {
        await chooseTransition(key, true);
      }
      await renderLeftTransitionPane();
      window.setInspectorContext('transition', { sceneId: sc.id });
      toast(`Transition set to ${key === 'cut' ? 'Clean Cut' : key}.`);
    } catch (e) {
      // Fallback to scene PATCH if cut index isn't a documentary real cut
      quickSceneEdit({ dataset: { sceneId: sc.id } }, 'transition', key);
      await renderLeftTransitionPane();
      window.setInspectorContext('transition', { sceneId: sc.id });
    }
  };

  window.selectTransitionBoundary = function (sceneId, seekAt = null) {
    if (!P) return;
    window.mgCloseIndividualInspector?.(true);
    transitionTarget = sceneId;
    if (seekAt !== null && Number.isFinite(seekAt)) {
      if (P.edit_mode === 'documentary' && typeof docSeekTimeline === 'function') docSeekTimeline(Math.max(0, seekAt - 0.35), false);
      else if (typeof seekEditor === 'function') seekEditor(Math.max(0, seekAt - 0.35), false);
    }
    window.setInspectorContext('transition', { sceneId });
    if (leftTab === 'transition') renderLeftTransitionPane();
  };

  /* =========================================================================
   * 2. UNIVERSAL DIRECT PC IMPORT (Files + Folder — Video, Photo, Music, Audio, SRT, Script!)
   * ========================================================================= */
  const EXT_VIDEO = new Set(['mp4', 'mov', 'mkv', 'webm', 'avi', 'm4v', 'mts', 'm2ts']);
  const EXT_IMAGE = new Set(['jpg', 'jpeg', 'png', 'webp', 'gif', 'bmp', 'tif', 'tiff']);
  const EXT_AUDIO = new Set(['mp3', 'wav', 'm4a', 'aac', 'flac', 'ogg', 'opus']);
  const EXT_SRT = new Set(['srt', 'vtt']);
  const EXT_SCRIPT = new Set(['txt', 'md', 'docx', 'json']);

  function setImportStatus(msg, isWarn = false) {
    const el = document.getElementById('left-import-status');
    if (!el) return;
    if (!msg) {
      el.hidden = true;
      el.textContent = '';
      return;
    }
    el.hidden = false;
    el.className = 'left-import-status' + (isWarn ? ' is-warn' : '');
    el.textContent = msg;
  }

  function classifyPCFile(file, forceKind = null) {
    if (forceKind) return forceKind;
    const name = String(file.name || '').trim();
    if (!name || name.startsWith('.')) return null;
    const ext = (name.split('.').pop() || '').toLowerCase();
    if (EXT_VIDEO.has(ext) || EXT_IMAGE.has(ext)) return 'asset';
    if (EXT_SRT.has(ext)) return 'srt';
    if (EXT_AUDIO.has(ext)) {
      const stem = name.toLowerCase();
      const looksLikeVo = /\b(vo|voiceover|narration|narrator|speech_master)\b/.test(stem);
      const looksLikeMusic = /\b(music|bgm|bed|score|ost|ambient|soundtrack|theme|loop|sfx)\b/.test(stem);
      if (looksLikeMusic) return 'music';
      if (looksLikeVo || !P?.voiceover) return 'voiceover';
      // When narration already exists, additional audio imports default to Background Music in documentary mode!
      return P?.edit_mode === 'documentary' ? 'music' : 'voiceover';
    }
    if (EXT_SCRIPT.has(ext)) return 'production_script';
    return null;
  }

  async function uploadMusicFileDirect(pid, file) {
    const form = new FormData();
    form.append('music', file);
    const resp = await fetch(`/api/projects/${pid}/documentary-music`, { method: 'POST', body: form });
    let data = {};
    try { data = await resp.json(); } catch (_) {}
    if (!resp.ok) throw new Error(data.error || `Could not import music (${resp.status}).`);
    if (typeof applyProjectMusic === 'function') applyProjectMusic(data);
    return data;
  }

  async function runUniversalPCImport(fileList, forceKind = null) {
    if (!P) {
      toast('Create or open a project first.');
      return;
    }
    const rawFiles = Array.from(fileList || []);
    const valid = [];
    for (const f of rawFiles) {
      const kind = classifyPCFile(f, forceKind);
      if (kind) valid.push({ file: f, kind });
    }
    if (!valid.length) {
      toast('No supported media, audio, music, or SRT files found in selection.');
      return;
    }
    const pid = P.id;
    let done = 0;
    const importedNames = [];
    const errors = [];

    for (const { file, kind } of valid) {
      done++;
      setImportStatus(`Importing ${done}/${valid.length}: ${file.name}…`);
      try {
        if (kind === 'music') {
          await uploadMusicFileDirect(pid, file);
          importedNames.push(`${file.name} (Music)`);
        } else if (typeof uploadWithProgress === 'function') {
          const updated = await uploadWithProgress(pid, kind, file, done, valid.length);
          if (P?.id === pid && updated?.id === pid) P = updated;
          importedNames.push(file.name);
        }
      } catch (err) {
        errors.push(`${file.name}: ${err.message || 'failed'}`);
      }
    }

    if (P?.id === pid) {
      try { P = await api('/api/projects/' + pid); } catch (_) {}
      if (typeof renderProject === 'function') renderProject();
      else if (typeof renderMediaPool === 'function') renderMediaPool();
    }
    if (errors.length) {
      setImportStatus(`Imported ${importedNames.length}/${valid.length} · ${errors[0]}`, true);
      toast(`Imported ${importedNames.length} file(s); ${errors.length} issue(s).`);
    } else {
      setImportStatus(`Imported ${importedNames.length} file${importedNames.length === 1 ? '' : 's'} straight from PC.`);
      setTimeout(() => setImportStatus(''), 4500);
      toast(`Imported ${importedNames.length} file${importedNames.length === 1 ? '' : 's'} into Media.`);
    }
  }

  window.pickUniversalMediaFiles = function (isFolder = false) {
    if (!P) {
      toast('Create or open a project first.');
      return;
    }
    const input = document.getElementById(isFolder ? 'universal-folder-picker' : 'universal-file-picker');
    if (!input) return;
    input.value = '';
    if (!isFolder) {
      input.setAttribute(
        'accept',
        'video/*,image/*,audio/*,.mp4,.mov,.mkv,.webm,.jpg,.jpeg,.png,.webp,.mp3,.wav,.m4a,.aac,.flac,.ogg,.opus,.srt,.txt,.md,.docx,.json'
      );
    }
    input.onchange = () => runUniversalPCImport(input.files, null);
    input.click();
  };

  window.pickSpecificFromPC = function (forceKind) {
    if (!P) { toast('Open a project first.'); return; }
    const input = document.getElementById('universal-file-picker');
    if (!input) return;
    input.value = '';
    const accepts = {
      srt: '.srt',
      voiceover: 'audio/*,.mp3,.wav,.m4a,.aac,.flac,.ogg,.opus',
      music: 'audio/*,.mp3,.wav,.m4a,.aac,.flac,.ogg,.opus',
      asset: 'video/*,image/*,.mp4,.mov,.mkv,.webm,.jpg,.jpeg,.png,.webp',
    };
    input.setAttribute('accept', accepts[forceKind] || '*/*');
    input.onchange = () => runUniversalPCImport(input.files, forceKind);
    input.click();
  };

  // Drag-and-drop straight onto Left Media Panel!
  document.addEventListener('DOMContentLoaded', () => {
    const mediaPane = document.getElementById('left-pane-media');
    if (mediaPane) {
      mediaPane.addEventListener('dragover', e => {
        e.preventDefault();
        mediaPane.classList.add('is-dragover');
      });
      mediaPane.addEventListener('dragleave', () => mediaPane.classList.remove('is-dragover'));
      mediaPane.addEventListener('drop', e => {
        e.preventDefault();
        mediaPane.classList.remove('is-dragover');
        if (e.dataTransfer?.files?.length) runUniversalPCImport(e.dataTransfer.files, null);
      });
    }

    // Clicking empty background in timeline returns Right Sidebar to Default Audio Inspector!
    const tlScroll = document.getElementById('timeline-scroll');
    tlScroll?.addEventListener('click', e => {
      if (e.target === tlScroll || e.target.id === 'timeline-content' || e.target.classList.contains('video-track') || e.target.classList.contains('audio-track') || e.target.classList.contains('music-track')) {
        const rect = document.getElementById('timeline-content')?.getBoundingClientRect();
        if (rect && typeof seekEditor === 'function') {
          const t = Math.max(0, (e.clientX - rect.left) / (timelineZoom || 12));
          seekEditor(t, false);
        }
        window.clearInspectorContext();
      }
    });
  });

  /* =========================================================================
   * 3. LIVE WEBAUDIO DSP FOR NOISE REDUCTION & NORMALIZE LOUDNESS IN PREVIEW
   * ========================================================================= */
  let audioDspCtx = null;
  const wiredMediaNodes = new WeakMap();

  function applyLiveAudioEnhancement() {
    if (!P) return;
    const lv = P.documentary_audio_levels || {};
    const nr = !!lv.noise_reduction;
    const norm = !!lv.normalize_loudness;
    if (!nr && !norm && !audioDspCtx) return;

    for (const id of ['program-narration', 'program-master']) {
      const el = document.getElementById(id);
      if (!el) continue;
      try {
        if (!audioDspCtx) {
          const AC = window.AudioContext || window.webkitAudioContext;
          if (!AC) return;
          audioDspCtx = new AC();
        }
        let chain = wiredMediaNodes.get(el);
        if (!chain) {
          const src = audioDspCtx.createMediaElementSource(el);
          const hp = audioDLPFilter(audioDspCtx, 'highpass', 80);
          const lp = audioDLPFilter(audioDspCtx, 'lowpass', 11500);
          const comp = audioDspCtx.createDynamicsCompressor();
          comp.threshold.value = -22;
          comp.knee.value = 18;
          comp.ratio.value = 3.2;
          comp.attack.value = 0.008;
          comp.release.value = 0.18;
          const makeup = audioDspCtx.createGain();
          chain = { src, hp, lp, comp, makeup };
          wiredMediaNodes.set(el, chain);
        }
        const { src, hp, lp, comp, makeup } = chain;
        src.disconnect();
        hp.disconnect();
        lp.disconnect();
        comp.disconnect();
        makeup.disconnect();

        let tail = src;
        if (nr) {
          tail.connect(hp);
          hp.connect(lp);
          tail = lp;
        }
        if (norm) {
          makeup.gain.value = 1.22;
          tail.connect(comp);
          comp.connect(makeup);
          tail = makeup;
        }
        tail.connect(audioDspCtx.destination);
        if (audioDspCtx.state === 'suspended' && editorPlaying) {
          audioDspCtx.resume().catch(() => {});
        }
      } catch (_) {}
    }
  }

  function audioDLPFilter(ctx, type, freq) {
    const f = ctx.createBiquadFilter();
    f.type = type;
    f.frequency.value = freq;
    return f;
  }

  window.toggleDocAudioFlag = async function (field, checked) {
    if (!P) return;
    const pid = P.id;
    P.documentary_audio_levels = { ...(P.documentary_audio_levels || {}), [field]: !!checked };
    applyLiveAudioEnhancement();
    try {
      const saved = await api(`/api/projects/${pid}/documentary-audio-levels`, 'PATCH', { [field]: !!checked });
      if (P?.id === pid) {
        P.documentary_audio_levels = {
          ...(P.documentary_audio_levels || {}),
          noise_reduction: !!saved.noise_reduction,
          normalize_loudness: !!saved.normalize_loudness,
        };
      }
      toast(`${field === 'noise_reduction' ? 'Noise reduction' : 'Loudness normalization'} ${checked ? 'enabled' : 'turned off'}.`);
    } catch (e) {
      toast(e.message);
    }
  };

  /* =========================================================================
   * 4. CONTEXT-SENSITIVE RIGHT SIDEBAR INSPECTOR (CapCut Property Inspector)
   * ========================================================================= */
  window.setInspectorContext = function (kind, payload = {}) {
    inspectorCtx = { kind: kind || 'audio', ...payload };
    if (kind !== 'motion') {
      window.mgCloseIndividualInspector?.(true);
    }
    if (typeof renderInspector === 'function') renderInspector(true);
  };

  window.clearInspectorContext = function () {
    inspectorCtx = { kind: 'audio' };
    if (typeof stickerSel !== 'undefined') stickerSel = null;
    window.mgCloseIndividualInspector?.(true);
    if (typeof renderInspector === 'function') renderInspector(true);
  };

  window.selectMediaPoolAsset = function (assetId) {
    if (!P) return;
    window.mgCloseIndividualInspector?.(true);
    const a = (P.assets || []).find(x => x.id === assetId);
    if (!a) return;
    const sceneIdx = (P.scenes || []).findIndex(s => s.asset_id === assetId);
    if (sceneIdx >= 0) {
      sceneIndex = sceneIdx;
      const sc = P.scenes[sceneIdx];
      if (P.edit_mode === 'documentary' && typeof docPictureSpans === 'function') {
        const sp = docPictureSpans(sc.frame_in / 30, sc.frame_out / 30)[0];
        if (sp && typeof docSeekTimeline === 'function') docSeekTimeline(sp.start, false);
      } else if (typeof seekEditor === 'function') {
        seekEditor(sc.frame_in / 30, false);
      }
    }
    window.setInspectorContext('media', { assetId });
  };

  window.selectMediaPoolAudio = function (which) {
    window.mgCloseIndividualInspector?.(true);
    window.setInspectorContext('audio', { focus: which });
  };

  window.selectMediaPoolSrt = function () {
    window.mgCloseIndividualInspector?.(true);
    window.switchLeftBrowserTab('caption');
    window.setInspectorContext('caption', { index: 0 });
  };

  /* --- Renderers for each Right Sidebar Context --- */
  window.selectedAudioTrackItems = window.selectedAudioTrackItems || new Set();

  function syncAudioTrackDomSelection() {
    const sel = window.selectedAudioTrackItems || new Set();
    for (const el of document.querySelectorAll('[data-audio-item]')) {
      const on = sel.has(el.dataset.audioItem);
      el.classList.toggle('is-track-selected', on);
      el.setAttribute('aria-pressed', String(on));
    }
  }

  window.clearAudioTrackSelection = function (rerender = false) {
    if (window.selectedAudioTrackItems?.size) {
      window.selectedAudioTrackItems = new Set();
      syncAudioTrackDomSelection();
      if (rerender && typeof renderInspector === 'function') renderInspector(true);
    }
  };

  window.handleAudioTrackItemClick = function (event, trackKind, itemId, seekTime = null) {
    if (event) event.stopPropagation();
    window.mgCloseIndividualInspector?.(true);
    const sel = window.selectedAudioTrackItems || new Set();
    if (event && (event.ctrlKey || event.metaKey)) {
      if (sel.has(itemId)) sel.delete(itemId);
      else sel.add(itemId);
    } else {
      sel.clear();
      sel.add(itemId);
    }
    window.selectedAudioTrackItems = sel;
    syncAudioTrackDomSelection();
    if (seekTime != null && !(event && (event.ctrlKey || event.metaKey))) {
      if (P?.edit_mode === 'documentary' && typeof docSeekTimeline === 'function') docSeekTimeline(Number(seekTime) || 0, false);
      else if (typeof seekEditor === 'function') seekEditor(Number(seekTime) || 0, false);
    }
    const tracksChosen = [...new Set([...sel].map(k => String(k).split(':')[0]))];
    window.setInspectorContext('audio', { focus: tracksChosen.length === 1 ? tracksChosen[0] : 'multi', tracks: tracksChosen });
  };

  function renderDefaultAudioInspector(host) {
    if (!P) return;
    const aSel = window.selectedAudioTrackItems || new Set();
    const selTracks = [...new Set([...aSel].map(k => String(k).split(':')[0]).filter(Boolean))];
    const focusTrack = inspectorCtx.focus && inspectorCtx.focus !== 'multi' ? inspectorCtx.focus : (selTracks.length === 1 ? selTracks[0] : '');
    const hasSelection = aSel.size > 0 || !!focusTrack;
    const labelMap = { narration: 'Narration', clip: 'Clip audio', music: 'Music', sfx: 'SFX' };
    const activeKey = focusTrack || (selTracks.length === 1 ? selTracks[0] : '');
    const activeLabel = activeKey ? labelMap[activeKey] || activeKey.charAt(0).toUpperCase() + activeKey.slice(1) : 'None selected';
    const lv = P.documentary_audio_levels || {};
    const vNarr = typeof docTrackVolume === 'object' ? (docTrackVolume.narration ?? lv.narration_percent ?? 100) : 100;
    const vClip = typeof docTrackVolume === 'object' ? (docTrackVolume.clip ?? lv.clip_percent ?? 100) : 100;
    const vMus = typeof docTrackVolume === 'object' ? (docTrackVolume.music ?? P.documentary_music?.volume_percent ?? 35) : 35;
    const nrOn = !!lv.noise_reduction;
    const normOn = !!lv.normalize_loudness;
    const hasMusic = !!(typeof docMusic === 'object' && docMusic?.file_present) || !!P?.documentary_music?.name;
    const musEnabled = typeof docMusic === 'object' ? !!docMusic.enabled : !!P?.documentary_music?.enabled;

    const getVol = (key) => {
      if (key === 'narration') return vNarr;
      if (key === 'clip') return vClip;
      if (key === 'music') return vMus;
      if (key.endsWith('_fade_in') || key.endsWith('_fade_out')) return docTrackVolume[key] ?? 0;
      return 100;
    };

    const sliderRow = (label, key, val, max) => `
      <div class="doc-volume-row${key === activeKey ? ' is-audio-focused' : ''}">
        <label for="doc-vol-${key}">${label}</label>
        <input id="doc-vol-${key}" type="range" min="0" max="${max}" step="1" value="${Math.round(val)}"
          oninput="previewDocVolume('${key}',this.value)" onchange="saveDocVolume('${key}',this.value)"
          ${!hasSelection ? 'disabled' : ''}>
        <input id="doc-vol-${key}-n" type="number" min="0" max="${max}" step="1" value="${Math.round(val)}"
          oninput="previewDocVolume('${key}',this.value)" onchange="saveDocVolume('${key}',this.value)"
          ${!hasSelection ? 'disabled' : ''}>
        <span>%</span>
      </div>`;

    host.innerHTML = `
      <div class="cc-inspector-card">
        <div class="cc-insp-section-title">Audio levels</div>
        <div class="doc-volume-control unified-audio-control${hasSelection ? '' : ' inactive'}" style="border:0;padding:0;background:transparent">
          <div style="margin-bottom:6px;font-size:10px;color:#6b7280;text-transform:uppercase;letter-spacing:.6px;font-weight:750">Controls: ${activeLabel}</div>
          ${sliderRow('Volume', activeKey || 'narration', getVol(activeKey || 'narration'), 150)}
          ${sliderRow('Fade in', (activeKey || 'narration') + '_fade_in', getVol((activeKey || 'narration') + '_fade_in'), 500)}
          ${sliderRow('Fade out', (activeKey || 'narration') + '_fade_out', getVol((activeKey || 'narration') + '_fade_out'), 500)}
        </div>
        ${!hasSelection ? '<div style="font-size:10px;color:#6b7280;padding:8px">Select narration, music or SFX on the timeline to adjust volume &amp; fades.</div>' : ''}
      </div>

      <div class="cc-inspector-card">
        <div class="cc-insp-section-title">Audio enhancement</div>
        <label class="cc-toggle-row">
          <div>
            <strong>Noise reduction</strong>
            <small>Cuts background hiss, hum &amp; room tone</small>
          </div>
          <input type="checkbox" ${nrOn ? 'checked' : ''} onchange="window.toggleDocAudioFlag('noise_reduction', this.checked)" ${!hasSelection ? 'disabled' : ''}>
        </label>
        <label class="cc-toggle-row">
          <div>
            <strong>Normalize loudness</strong>
            <small>Balances narration &amp; clips to −14 LUFS</small>
          </div>
          <input type="checkbox" ${normOn ? 'checked' : ''} onchange="window.toggleDocAudioFlag('normalize_loudness', this.checked)" ${!hasSelection ? 'disabled' : ''}>
        </label>
      </div>

      <div class="cc-inspector-card">
        <div class="cc-insp-section-title">Audio tracks</div>
        <div class="cc-audio-file-row">
          <span>🎙 ${esc(P.voiceover?.name || 'No narration uploaded')}</span>
          <button type="button" class="cc-mini-btn" onclick="window.pickSpecificFromPC('voiceover')">${P.voiceover ? 'Replace' : '+ Import'}</button>
        </div>
        <div class="cc-audio-file-row">
          <span>♪ ${esc(hasMusic ? (docMusic?.name || P.documentary_music?.name || 'Background music') : 'No background music')}</span>
          <div style="display:flex;gap:4px">
            ${hasMusic ? `<button type="button" class="cc-mini-btn" onclick="docToggleMusic()">${musEnabled ? 'Mute' : 'Unmute'}</button>` : ''}
            <button type="button" class="cc-mini-btn" onclick="window.pickSpecificFromPC('music')">${hasMusic ? 'Replace' : '+ Import'}</button>
          </div>
        </div>
      </div>`;
  }

  function renderMediaItemInspector(host) {
    const a = (P?.assets || []).find(x => x.id === inspectorCtx.assetId);
    if (!a) {
      inspectorCtx = { kind: 'audio' };
      renderDefaultAudioInspector(host);
      return;
    }
    const isPhoto = a.kind === 'image';
    setInspectorChrome('Media settings', isPhoto ? 'PHOTO' : 'VIDEO', true);
    const usedCount = (P?.scenes || []).filter(s => s.asset_id === a.id).length;
    const poster = `/api/projects/${P.id}/assets/${a.id}/poster?v=${encodeURIComponent(a.revision || a.id)}`;

    host.innerHTML = `
      <div class="cc-inspector-card">
        <div class="cc-media-preview-box">
          ${isPhoto
            ? `<img src="${esc(a.url || poster)}" alt="${esc(a.name)}">`
            : `<video src="${esc(a.url)}" controls playsinline preload="metadata"></video>`}
        </div>
        <div class="mini-meta" style="margin-top:8px"><span>File</span><span>${esc(a.original_name || a.name)}</span></div>
        ${!isPhoto && a.duration ? `<div class="mini-meta"><span>Duration</span><span>${fmtSec(a.duration)}</span></div>` : ''}
        <div class="mini-meta"><span>Timeline usage</span><span>${usedCount} shot${usedCount === 1 ? '' : 's'}</span></div>
      </div>

      <div class="cc-inspector-card">
        <div class="cc-insp-section-title">Actions</div>
        <div class="cc-action-stack">
          ${usedCount ? `<button type="button" class="button secondary" onclick="window.jumpToFirstAssetScene('${esc(a.id)}')">Jump to timeline shot</button>` : ''}
          ${isPhoto ? `<button type="button" class="button secondary" onclick="openPhotoCrop({asset:'${esc(a.id)}'})">Crop photo</button>` : ''}
          ${isPhoto && typeof openFeaturedPhotoPicker === 'function' ? `<button type="button" class="button secondary" onclick="openFeaturedPhotoPicker('${esc(a.id)}')">Assign to person</button>` : ''}
          <button type="button" class="button secondary" onclick="window.pickSpecificFromPC('asset')">+ Import / replace from PC</button>
          <button type="button" class="button secondary" onclick="removeAsset('${esc(a.id)}');window.clearInspectorContext()">Remove from project</button>
        </div>
      </div>`;
  }

  window.jumpToFirstAssetScene = function (assetId) {
    const idx = (P?.scenes || []).findIndex(s => s.asset_id === assetId);
    if (idx >= 0) selectEditorScene(idx);
  };

  function renderStickerContextInspector(host) {
    const id = inspectorCtx.id || (typeof stickerSel !== 'undefined' ? stickerSel : null);
    const s = id && typeof stickerById === 'function' ? stickerById(id) : null;
    if (!s) {
      inspectorCtx = { kind: 'audio' };
      renderDefaultAudioInspector(host);
      return;
    }
    stickerSel = s.id;
    const k = typeof stickerKind === 'function' ? stickerKind(s.sticker) : null;
    setInspectorChrome('Sticker settings', k?.name || 'Sticker', true);
    host.innerHTML = `
      <div class="cc-inspector-card">
        <div class="sticker-adjust" style="border:0;padding:0;background:transparent">
          <div class="sticker-adjust-head">
            <img src="${esc(k?.url || '')}" alt="">
            <strong>${esc(k?.name || 'Sticker')}</strong>
          </div>
          ${stickerStepHTML('Size', 'width', s.width * 100, '%')}
          ${stickerStepHTML('Left ↔ right', 'center_x', s.center_x * 100, '%')}
          ${stickerStepHTML('Up ↕ down', 'center_y', s.center_y * 100, '%')}
          ${stickerStepHTML('Opacity', 'opacity', (s.opacity ?? 1) * 100, '%')}
          ${stickerStepHTML('Starts at', 'start_s', s.start_s, 's')}
          ${stickerStepHTML('Length', 'duration_s', s.duration_s, 's')}
          <div class="brand-buttons" style="margin-top:10px">
            <button type="button" class="cta-btn" onclick="centreSticker()">Centre</button>
            <button type="button" class="cta-btn subtle" onclick="removeSticker('${esc(s.id)}');window.clearInspectorContext()">Delete sticker</button>
          </div>
          <p class="small" id="sticker-save-status">Drag directly on the monitor to position.</p>
        </div>
      </div>`;
  }

  async function renderCaptionContextInspector(host) {
    await ensureCaptionCat();
    const blocks = P?.srt?.blocks || [];
    const idx = Math.max(0, Math.min(Math.max(0, blocks.length - 1), Number(inspectorCtx.index) || 0));
    const cue = blocks[idx] || null;
    setInspectorChrome('Caption settings', cue ? `SRT #${idx + 1}` : 'Style', true);

    const presets = captionCatalogue?.presets || [];
    const curPreset = (typeof captionLook === 'function' ? captionLook()?.key : null) || captionCatalogue?.selected || 'documentary';
    const sizes = captionCatalogue?.sizes || [{ key: 'small', label: 'Small' }, { key: 'medium', label: 'Medium' }, { key: 'large', label: 'Large' }];
    const positions = captionCatalogue?.positions || [{ key: 'bottom', label: 'Bottom' }, { key: 'middle', label: 'Middle' }, { key: 'top', label: 'Top' }];

    host.innerHTML = `
      ${cue ? `
      <div class="cc-inspector-card">
        <div class="cc-insp-section-title">Selected caption · ${fmtSec((cue.start_ms || 0) / 1000)} → ${fmtSec((cue.end_ms || 0) / 1000)}</div>
        <textarea id="cc-cap-edit-text" rows="3" class="cc-cap-textarea">${esc(cue.text)}</textarea>
        <div style="display:flex;justify-content:space-between;align-items:center;margin-top:6px;gap:6px">
          <div style="display:flex;gap:4px">
            <button type="button" class="cc-mini-btn" ${idx <= 0 ? 'disabled' : ''} onclick="window.selectCaptionBlock(${idx - 1})">← Prev</button>
            <button type="button" class="cc-mini-btn" ${idx >= blocks.length - 1 ? 'disabled' : ''} onclick="window.selectCaptionBlock(${idx + 1})">Next →</button>
          </div>
          <button type="button" class="button secondary" onclick="window.saveSelectedCaptionText(${idx})">Save text</button>
        </div>
      </div>` : ''}

      <div class="cc-inspector-card">
        <div class="cc-insp-section-title">Caption style &amp; layout</div>
        <label class="compact-scene-control">Preset look
          <select onchange="window.pickInlineCaptionPreset(this.value)">
            ${presets.map(p => `<option value="${esc(p.key)}" ${p.key === curPreset ? 'selected' : ''}>${esc(p.label)}</option>`).join('')}
          </select>
        </label>
        <label class="compact-scene-control">Font size
          <select onchange="setCaptionLayout('caption_size', this.value)">
            ${sizes.map(s => `<option value="${esc(s.key)}" ${s.key === (P?.caption_size || 'medium') ? 'selected' : ''}>${esc(s.label)}</option>`).join('')}
          </select>
        </label>
        <label class="compact-scene-control">Position
          <select onchange="setCaptionLayout('caption_position', this.value)">
            ${positions.map(p => `<option value="${esc(p.key)}" ${p.key === (P?.caption_position || 'bottom') ? 'selected' : ''}>${esc(p.label)}</option>`).join('')}
          </select>
        </label>
        <label class="cc-toggle-row" style="margin-top:6px">
          <div><strong>Show in preview (CC)</strong></div>
          <input type="checkbox" ${editorCC ? 'checked' : ''} onchange="setCaptionPreview(this.checked)">
        </label>
        <label class="cc-toggle-row">
          <div><strong>Burn into exported MP4</strong></div>
          <input type="checkbox" ${P?.burn_captions === true ? 'checked' : ''} onchange="setCaptionBurn(this.checked)">
        </label>
      </div>`;
  }

  window.saveSelectedCaptionText = async function (idx) {
    if (!P) return;
    const ta = document.getElementById('cc-cap-edit-text');
    const txt = String(ta?.value || '').trim();
    if (!txt) { toast('Caption text cannot be empty.'); return; }
    try {
      const res = await api(`/api/projects/${P.id}/srt-block`, 'PATCH', { index: idx, text: txt });
      if (res.project) P = res.project;
      if (typeof docTrackCache === 'object' && docTrackCache) docTrackCache.captionKey = '';
      if (typeof renderTimeline === 'function') renderTimeline();
      if (typeof docUpdatePosition === 'function' && P.edit_mode === 'documentary') docUpdatePosition();
      if (leftTab === 'caption') renderLeftCaptionPane();
      toast('Caption updated.');
    } catch (e) {
      toast(e.message);
    }
  };

  async function renderTransitionContextInspector(host) {
    if (typeof loadTransitionCatalogue === 'function') await loadTransitionCatalogue();
    const sc = resolveActiveCutScene();
    if (!sc) {
      inspectorCtx = { kind: 'audio' };
      renderDefaultAudioInspector(host);
      return;
    }
    const ss = scenes();
    const idx = ss.indexOf(sc);
    setInspectorChrome('Transition settings', idx >= 0 ? `Cut ${idx + 1}` : 'Cut', true);

    const catList = docTrDataCache?.catalogue?.transitions || transitionCatalogue?.transitions || [];
    const curKey = sc.transition || 'cut';
    const curFrames = Number(sc.transition_handle_frames || (curKey === 'cut' ? 0 : 14));
    const curAudio = sc.transition_audio || 'clean';
    const curLocked = !!sc.transition_locked;

    host.innerHTML = `
      <div class="cc-inspector-card">
        <div class="cc-insp-section-title">Cut ${idx + 1} · Shot ${idx + 1} → Shot ${Math.min(ss.length, idx + 2)}</div>
        <label class="compact-scene-control">Visual transition
          <select onchange="window.pickInlineTransition(this.value)">
            ${catList.map(t => `<option value="${esc(t.key)}" ${t.key === curKey ? 'selected' : ''}>${esc(t.label)}</option>`).join('')}
          </select>
        </label>
        <label class="compact-scene-control">Duration (${(curFrames / 30).toFixed(2)}s · ${curFrames} frames)
          <input type="range" min="4" max="30" step="1" value="${Math.max(4, curFrames || 14)}" ${curKey === 'cut' ? 'disabled' : ''}
            onchange="window.updateCutTransitionMeta('${esc(sc.id)}', ${idx}, '${esc(curKey)}', Number(this.value), '${esc(curAudio)}', ${curLocked})">
        </label>
        <label class="compact-scene-control">Transition audio bridge
          <select ${curKey === 'cut' ? 'disabled' : ''} onchange="window.updateCutTransitionMeta('${esc(sc.id)}', ${idx}, '${esc(curKey)}', ${Math.max(6, curFrames || 14)}, this.value, ${curLocked})">
            ${AUDIO_BRIDGE_OPTIONS.map(([k, lbl]) => `<option value="${k}" ${k === curAudio ? 'selected' : ''}>${lbl}</option>`).join('')}
          </select>
        </label>
        <label class="cc-toggle-row">
          <div><strong>Lock transition</strong><small>Prevents auto-direct from changing this cut</small></div>
          <input type="checkbox" ${curLocked ? 'checked' : ''} onchange="window.toggleCutTransitionLock('${esc(sc.id)}', ${idx}, this.checked)">
        </label>
      </div>

      <div class="cc-inspector-card">
        <div class="cc-insp-section-title">Quick actions</div>
        <div class="cc-action-stack">
          <button type="button" class="button secondary" onclick="window.autoDirectInlineTransitions()">✦ Story-led Auto-Direct All</button>
          <button type="button" class="button secondary" onclick="window.regenerateOneCut('${esc(sc.id)}', ${idx})">🔄 Regenerate This Cut</button>
          ${curKey !== 'cut' ? `<button type="button" class="button secondary" onclick="window.pickInlineTransition('cut')">Reset to Clean Cut</button>` : ''}
        </div>
      </div>`;
  }

  window.updateCutTransitionMeta = async function (sceneId, cutIdx, key, frames, audioProfile) {
    if (!P) return;
    try {
      if (P.edit_mode === 'documentary') {
        const res = await api(`/api/projects/${P.id}/documentary-transitions/regenerate`, 'POST', {
          cut_index: cutIdx,
          key,
          frames,
          audio: audioProfile,
        });
        if (res.project) P = res.project;
      } else {
        await api(`/api/projects/${P.id}/scenes/${sceneId}?compact=1`, 'PATCH', {
          transition: key,
          transition_handle_frames: frames,
        });
      }
      renderInspector(true);
      toast('Transition timing & audio updated.');
    } catch (e) {
      toast(e.message);
    }
  };

  window.toggleCutTransitionLock = async function (sceneId, cutIdx, locked) {
    if (!P) return;
    try {
      const res = await api(`/api/projects/${P.id}/documentary-transitions`, 'POST', {
        action: 'lock',
        scene_id: sceneId,
        into: true,
        locked: !!locked,
      });
      if (res.project) P = res.project;
      renderInspector(true);
      toast(locked ? 'Transition locked.' : 'Transition unlocked.');
    } catch (e) {
      toast(e.message);
    }
  };

  window.regenerateOneCut = async function (sceneId, cutIdx) {
    if (!P) return;
    try {
      const res = await api(`/api/projects/${P.id}/documentary-transitions/regenerate`, 'POST', {
        cut_index: cutIdx,
        style: 'cinematic',
      });
      if (res.project) P = res.project;
      docTrCachePid = '';
      renderInspector(true);
      if (typeof renderTimeline === 'function') renderTimeline();
      toast('Cut regenerated.');
    } catch (e) {
      toast(e.message);
    }
  };

  function renderShotOnlyInspector(host) {
    const chosen = selectedScenes();
    const s = chosen.find(x => x.id === scenes()[sceneIndex]?.id) || chosen[0] || scenes()[sceneIndex];
    if (!s) {
      inspectorCtx = { kind: 'audio' };
      renderDefaultAudioInspector(host);
      return;
    }
    const count = Math.max(1, chosen.length);
    const label = count > 1 ? `${count} clips` : (s.plan_row?.shot_id || ('Shot ' + (sceneIndex + 1)));
    setInspectorChrome('Shot settings', label, true);
    const a = assets().find(x => x.id === s.asset_id);
    const scaleTarget = chosen[0] || s;
    const scaleValue = scaleTarget ? effectivePictureScale(scaleTarget) : 100;
    const panYValue = scaleTarget && typeof window.effectivePicturePanY === 'function' ? window.effectivePicturePanY(scaleTarget) : 0;
    const panXValue = scaleTarget && typeof window.effectivePicturePanX === 'function' ? window.effectivePicturePanX(scaleTarget) : 0;
    const scaleMixed = new Set(chosen.map(effectivePictureScale)).size > 1;
    const hasCustomFraming = chosen.some(x => x.picture_scale != null || (Number(x.picture_pan_y) || 0) !== 0 || (Number(x.picture_pan_x) || 0) !== 0);
    const isBalancedMiddle = Math.abs(panYValue) < 0.5 && Math.abs(panXValue) < 0.5;
    const transitionKey = s.transition || 'cut';

    host.innerHTML = `
      <div class="cc-inspector-card">
        <div class="cc-insp-section-title" style="display:flex;justify-content:space-between;align-items:center">
          <span>Scale &amp; frame position</span>
          <span class="mg-indiv-sub" style="font-size:10.5px;color:#93c5fd">${count} selected${scaleMixed ? ' · mixed' : ''}</span>
        </div>
        <div class="slot-scale-control" style="border:0;padding:0;background:transparent">
          <label for="slot-scale-range" style="display:flex;justify-content:space-between">
            <span>Zoom (50% out – 250% in)</span>
            <strong>${Math.round(scaleValue)}%</strong>
          </label>
          <div class="slot-scale-row">
            <input id="slot-scale-range" type="range" min="50" max="250" step="1" value="${Math.round(scaleValue)}" oninput="previewSlotScale(this.value)" onchange="saveSlotScale(this.value)">
            <input id="slot-scale-number" type="number" min="50" max="250" step="1" value="${Math.round(scaleValue)}" oninput="previewSlotScale(this.value)" onchange="saveSlotScale(this.value)">
            <span>%</span>
          </div>

          <label for="slot-pany-range" style="display:flex;justify-content:space-between;margin-top:8px">
            <span>Vertical position (Up ↕ Down)</span>
            <strong>${panYValue > 0 ? '+' : ''}${Math.round(panYValue)}</strong>
          </label>
          <div class="slot-scale-row">
            <input id="slot-pany-range" type="range" min="-100" max="100" step="1" value="${Math.round(panYValue)}" oninput="window.previewSlotPan(this.value)" onchange="window.saveSlotPanY(this.value)">
            <input id="slot-pany-number" type="number" min="-100" max="100" step="1" value="${Math.round(panYValue)}" oninput="window.previewSlotPan(this.value)" onchange="window.saveSlotPanY(this.value)">
          </div>

          <div style="display:flex;gap:6px;margin-top:8px;flex-wrap:wrap">
            <button type="button" class="cc-mini-btn" onclick="window.balanceSelectedFrameMiddle()" ${isBalancedMiddle ? 'disabled' : ''} title="Center frame vertically and horizontally">Balance in middle</button>
            <button type="button" class="cc-mini-btn" onclick="window.resetSelectedFraming()" ${!hasCustomFraming ? 'disabled' : ''}>Reset framing</button>
          </div>
          <p class="small" style="margin:6px 0 0;opacity:0.74;font-size:11px">Tip: Drag directly up/down on the preview screen to position the selected clip${count > 1 ? 's' : ''}.</p>
        </div>
      </div>

      <div class="cc-inspector-card">
        <div class="cc-insp-section-title">Clip &amp; source</div>
        <div class="inspector-group compact-scene-control">
          <label>Picture source</label>
          <select aria-label="Picture source" ${P.script_moving_only ? 'disabled' : ''} data-scene-id="${s.id}" onchange="quickSceneEdit(this,'asset_id',this.value||null)">
            ${options([['', 'Choose media'], ...(P.assets || []).filter(x => !P.script_moving_only || x.kind === 'video' || (s.plan_row?.uploaded_photo && x.kind === 'image' && !x.derived_from)).map(x => [x.id, (x.verified ? '✓ ' : '') + (x.original_name || x.name)])], s.asset_id || '')}
          </select>
        </div>
        ${typeof sourceTimingHTML === 'function' ? sourceTimingHTML(s, a) : ''}
        <div class="mini-meta" style="margin-top:6px">
          <span>Exit transition</span>
          <button type="button" class="cc-mini-btn" onclick="window.openTransitionLibrary('${esc(s.id)}')">${esc(transitionKey)} → Edit</button>
        </div>
        <label class="check-label compact-scene-control" style="margin-top:8px">
          <input type="checkbox" data-scene-id="${s.id}" onchange="quickSceneEdit(this,'approved',this.checked)" ${s.approved ? 'checked' : ''}>
          Picture reviewed / approved
        </label>
        <p id="scene-save-status" class="scene-save-status" role="status">Applies strictly to selected clip${count > 1 ? 's' : ''}</p>
      </div>`;
  }

  function renderNameLabelContextInspector(host) {
    setInspectorChrome('Name Label', 'Animated', true);
    if (typeof window.renderNameLabelInspectorHTML === 'function') {
      host.innerHTML = window.renderNameLabelInspectorHTML(inspectorCtx.labelId);
    } else {
      renderDefaultAudioInspector(host);
    }
  }

  /* =========================================================================
   * 5. CLICK MONITOR TO SELECT CURRENT SCENE + ON-SCREEN FRAME DRAG & AUDIO MARQUEE
   * ========================================================================= */
  function resolveActiveSceneAtPlayhead() {
    const all = typeof scenes === 'function' ? scenes() : [];
    if (!all.length) return null;
    if (P?.edit_mode === 'documentary' && typeof window.docActiveSceneAtPlayhead === 'function') {
      return window.docActiveSceneAtPlayhead();
    }
    const t = typeof editorTime === 'function' ? editorTime() : 0;
    const idx = all.findIndex(s => s.frame_in / 30 <= t && t < s.frame_out / 30);
    return idx >= 0 ? all[idx] : (all[sceneIndex] || all[0] || null);
  }
  window.resolveActiveSceneAtPlayhead = resolveActiveSceneAtPlayhead;

  function initMonitorFrameSelectionAndPan() {
    const frame = document.getElementById('monitor-frame');
    if (!frame || frame._ccFrameWired) return;
    frame._ccFrameWired = true;

    let panDrag = null;

    frame.addEventListener('pointerdown', e => {
      if (e.button !== 0 || !P) return;
      // Ignore clicks on interactive overlays (stickers, buttons, empty-state buttons)
      if (e.target.closest('button, a, input, select, .sticker-item, #monitor-empty button')) return;
      const activeScene = resolveActiveSceneAtPlayhead();
      if (!activeScene) return;

      const all = scenes();
      const idx = all.findIndex(s => s.id === activeScene.id);
      const startPanY = typeof window.effectivePicturePanY === 'function' ? window.effectivePicturePanY(activeScene) : 0;
      const startPanX = typeof window.effectivePicturePanX === 'function' ? window.effectivePicturePanX(activeScene) : 0;

      panDrag = {
        pointerId: e.pointerId,
        startX: e.clientX,
        startY: e.clientY,
        moved: false,
        scene: activeScene,
        sceneIdx: idx >= 0 ? idx : sceneIndex,
        startPanY,
        startPanX,
        curPanY: startPanY,
        curPanX: startPanX,
      };
    });

    frame.addEventListener('pointermove', e => {
      if (!panDrag || panDrag.pointerId !== e.pointerId) return;
      const dx = e.clientX - panDrag.startX;
      const dy = e.clientY - panDrag.startY;
      if (!panDrag.moved && Math.hypot(dx, dy) > 5) {
        panDrag.moved = true;
        // If the dragged scene isn't part of the current selection, select ONLY this single active scene!
        if (!selectedSlotIds.has(panDrag.scene.id)) {
          selectedSlotIds = new Set([panDrag.scene.id]);
          selectionExplicitlyEmpty = false;
          sceneIndex = panDrag.sceneIdx;
          window.clearAudioTrackSelection?.(false);
          window.mgCloseIndividualInspector?.(true);
          inspectorCtx = { kind: 'shot' };
          if (typeof markSelected === 'function') markSelected();
        }
        try { frame.setPointerCapture(e.pointerId); } catch (_) {}
        frame.classList.add('is-panning-frame');
      }
      if (!panDrag.moved) return;
      e.preventDefault();
      const rect = frame.getBoundingClientRect();
      const deltaY = (dy / Math.max(120, rect.height * 0.45)) * 100;
      const deltaX = (dx / Math.max(160, rect.width * 0.45)) * 100;
      panDrag.curPanY = Math.max(-100, Math.min(100, Math.round(panDrag.startPanY + deltaY)));
      panDrag.curPanX = Math.max(-100, Math.min(100, Math.round(panDrag.startPanX + deltaX)));
      window.previewSlotPan?.(panDrag.curPanY, panDrag.curPanX);
    });

    const endPanOrClick = e => {
      if (!panDrag || panDrag.pointerId !== e.pointerId) return;
      const d = panDrag;
      panDrag = null;
      frame.classList.remove('is-panning-frame');
      if (e.type === 'pointercancel') {
        slotScalePreview = null;
        if (typeof syncPictureScale === 'function') syncPictureScale();
        return;
      }
      if (d.moved) {
        window.saveSlotFramePatch?.({ picture_pan_y: d.curPanY, picture_pan_x: d.curPanX });
        return;
      }
      // Clean click on the Program Monitor screen -> select ONLY the single active scene at playhead!
      window.clearAudioTrackSelection?.(false);
      window.mgCloseIndividualInspector?.(true);
      selectedSlotIds = new Set([d.scene.id]);
      selectionExplicitlyEmpty = false;
      sceneIndex = d.sceneIdx;
      slotScalePreview = null;
      if (typeof docTrackCache === 'object' && docTrackCache) docTrackCache.videoKey = '';
      if (typeof markSelected === 'function') markSelected();
      if (typeof renderTimeline === 'function' && P?.edit_mode !== 'documentary') renderTimeline();
      else if (typeof docRenderTimeline === 'function' && P?.edit_mode === 'documentary') docRenderTimeline();
      window.setInspectorContext('shot');
      if (typeof syncPictureScale === 'function') syncPictureScale();
    };

    frame.addEventListener('pointerup', endPanOrClick);
    frame.addEventListener('pointercancel', endPanOrClick);

    // Double-click on Program Monitor centers/balances the selected clip in the middle!
    frame.addEventListener('dblclick', e => {
      if (e.target.closest('button, a, input, select, .sticker-item')) return;
      if (selectedSlotIds.size > 0) {
        window.balanceSelectedFrameMiddle?.();
        toast('Frame balanced in the middle.');
      }
    });

    // Ctrl/Alt + Mouse Wheel on Program Monitor zooms the selected clip(s) smoothly (50% - 250%)
    let wheelSaveTimer = 0;
    frame.addEventListener('wheel', e => {
      if (!(e.ctrlKey || e.metaKey || e.altKey) || !P) return;
      const activeScene = resolveActiveSceneAtPlayhead();
      if (!activeScene) return;
      e.preventDefault();
      if (!selectedSlotIds.size) {
        selectedSlotIds = new Set([activeScene.id]);
        selectionExplicitlyEmpty = false;
        window.setInspectorContext('shot');
        if (typeof markSelected === 'function') markSelected();
      }
      const chosen = selectedScenes();
      const base = slotScalePreview?.value ?? effectivePictureScale(chosen[0] || activeScene);
      const next = Math.max(50, Math.min(250, Math.round(base + (e.deltaY < 0 ? 5 : -5))));
      previewSlotScale(next);
      clearTimeout(wheelSaveTimer);
      wheelSaveTimer = setTimeout(() => saveSlotScale(next), 220);
    }, { passive: false });
  }

  function initAudioTrackMarqueeSelection() {
    for (const [trackSelector, trackKind] of [
      ['#audio-track', 'narration'],
      ['#music-track', 'music'],
      ['#doc-source-track', 'clip'],
    ]) {
      const track = document.querySelector(trackSelector);
      if (!track || track._ccAudioMarqueeWired) continue;
      track._ccAudioMarqueeWired = true;
      let drag = null;

      track.addEventListener('pointerdown', e => {
        if (e.button !== 0 || !P) return;
        // On #doc-source-track, starting directly on a sound-bite clip drags the bite unless Ctrl/Shift is held or user starts on empty track space
        if (trackKind === 'clip' && e.target.closest('.doc-audio-bite') && !e.shiftKey && !e.ctrlKey && !e.metaKey) return;
        const rect = track.getBoundingClientRect();
        const nodes = [...track.querySelectorAll('[data-audio-item]')].map(n => {
          const cr = n.getBoundingClientRect();
          return { node: n, id: n.dataset.audioItem, left: cr.left - rect.left, right: cr.right - rect.left };
        });
        if (!nodes.length) return;
        drag = {
          pointerId: e.pointerId,
          startX: e.clientX - rect.left,
          startClientX: e.clientX,
          add: e.ctrlKey || e.metaKey,
          initial: new Set(window.selectedAudioTrackItems || []),
          active: false,
          nodes,
        };
      });

      track.addEventListener('pointermove', e => {
        if (!drag || drag.pointerId !== e.pointerId) return;
        const rect = track.getBoundingClientRect();
        const curX = e.clientX - rect.left;
        if (!drag.active && Math.abs(e.clientX - drag.startClientX) > 6) {
          drag.active = true;
          try { track.setPointerCapture(e.pointerId); } catch (_) {}
        }
        if (!drag.active) return;
        e.preventDefault();
        const left = Math.min(drag.startX, curX), right = Math.max(drag.startX, curX);
        let box = track.querySelector('.selection-marquee');
        if (!box) {
          box = document.createElement('div');
          box.className = 'selection-marquee';
          track.appendChild(box);
        }
        box.style.left = left + 'px';
        box.style.width = (right - left) + 'px';
        const next = drag.add ? new Set(drag.initial) : new Set();
        for (const item of drag.nodes) {
          if (item.left < right && item.right > left) next.add(item.id);
        }
        window.selectedAudioTrackItems = next;
        syncAudioTrackDomSelection();
      });

      const finish = e => {
        if (!drag || drag.pointerId !== e.pointerId) return;
        const wasActive = drag.active;
        drag = null;
        track.querySelector('.selection-marquee')?.remove();
        if (wasActive && e.type !== 'pointercancel') {
          const sel = window.selectedAudioTrackItems || new Set();
          const tracksChosen = [...new Set([...sel].map(k => String(k).split(':')[0]))];
          window.setInspectorContext('audio', { focus: tracksChosen.length === 1 ? tracksChosen[0] : trackKind, tracks: tracksChosen });
        }
      };
      track.addEventListener('pointerup', finish);
      track.addEventListener('pointercancel', finish);
    }
  }

  window.renderCtaInspector = function (host) {
    if (!P) {
      host.innerHTML = '<div class="cc-inspector-card"><div class="cc-insp-section-title">Channel CTA & Watermark</div><p class="small">Open a project to configure CTA and watermark settings.</p></div>';
      return;
    }
    const panel = typeof brandingPanelHTML === 'function' ? brandingPanelHTML() : '<p class="small">Watermark settings unavailable.</p>';
    host.innerHTML = `
      <div class="cc-inspector-card">
        <div class="cc-insp-section-title">Channel CTA & Watermark</div>
        ${panel}
      </div>`;
  };

  // Override global renderInspector so Right Sidebar follows CapCut context rules!
  window.renderInspector = function (force = false) {
    initMonitorFrameSelectionAndPan();
    initAudioTrackMarqueeSelection();
    if (typeof window.mgRenderIndividualInspectorIfActive === 'function' && window.mgRenderIndividualInspectorIfActive()) {
      return;
    }
    const host = document.getElementById('inspector-content');
    if (!host) return;
    if (P?.edit_mode === 'documentary' && editorPlaying && !force) return;

    // If a sticker is actively selected on the monitor, route to Sticker inspector
    if (typeof stickerSel !== 'undefined' && stickerSel && inspectorCtx.kind !== 'sticker') {
      inspectorCtx = { kind: 'sticker', id: stickerSel };
    }

    applyLiveAudioEnhancement();

    const kind = inspectorCtx.kind || 'audio';
    if (kind === 'shot') {
      renderShotOnlyInspector(host);
    } else if (kind === 'name_label') {
      renderNameLabelContextInspector(host);
    } else if (kind === 'media') {
      renderMediaItemInspector(host);
    } else if (kind === 'sticker') {
      renderStickerContextInspector(host);
    } else if (kind === 'caption') {
      renderCaptionContextInspector(host);
    } else if (kind === 'transition') {
      renderTransitionContextInspector(host);
    } else if (kind === 'cta') {
      renderCtaInspector(host);
    } else {
      renderDefaultAudioInspector(host);
    }
  };
})();
