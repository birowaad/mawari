/* Athar behaviour tracker
 * Measures, per content unit: dwell time (only while the tab is visible),
 * user-driven 3D interactions (rotate/zoom via model-viewer), completion,
 * skips, replays, quiz result. Events are batched to /api/events.
 *
 *   HGTracker.startView(contentId)
 *   HGTracker.interaction(kind)            // e.g. 'rotate', 'hotspot', 'ar_enter'
 *   HGTracker.markCompleted() / markReplayed()
 *   HGTracker.endView({skipped, quiz_correct})
 *   HGTracker.recClick(impressionId, contentId, position)
 *   HGTracker.rate(contentId, score1to5)  // explicit relevance label
 */
(function () {
  const queue = [];
  let cur = null;                 // current view
  let lastCam = 0;
  let pending = Promise.resolve();

  const now = () => performance.now();
  const push = (ev) => { ev.ts = Date.now() / 1000; queue.push(ev); if (queue.length >= 5) flush(); };

  function flush(useBeacon) {
    if (!queue.length) return pending;
    const body = JSON.stringify(queue.splice(0, queue.length));
    if (useBeacon && navigator.sendBeacon) {
      navigator.sendBeacon('/api/events', new Blob([body], { type: 'application/json' }));
    } else {
      // serialise requests so the server receives events in the order they happened
      pending = pending.then(() => fetch('/api/events', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                             body, credentials: 'same-origin', keepalive: true })).catch(() => {});
    }
    return pending;
  }

  function visibleMs() {
    if (!cur) return 0;
    return cur.accum + (cur.since !== null ? now() - cur.since : 0);
  }

  const T = {
    startView(contentId) {
      if (cur && cur.id === contentId) return;
      if (cur) T.endView({ skipped: false });
      cur = { id: contentId, accum: 0, since: document.hidden ? null : now(),
              interactions: 0, completed: false, replayed: false };
      push({ type: 'view_start', content_id: contentId });
    },
    interaction(kind) {
      if (!cur) return;
      cur.interactions += 1;
      push({ type: 'interaction', content_id: cur.id, kind });
    },
    markCompleted() { if (cur) cur.completed = true; },
    markReplayed() { if (cur) cur.replayed = true; },
    endView(opts = {}) {
      if (!cur) return;
      const dwell = visibleMs() / 1000;
      push({ type: 'view_end', content_id: cur.id, dwell_sec: Math.round(dwell * 10) / 10,
             interactions: cur.interactions, completed: cur.completed,
             replayed: cur.replayed,
             skipped: opts.skipped ?? (dwell < 5 && !cur.completed),
             quiz_correct: opts.quiz_correct ?? null });
      cur = null;
      flush();
    },
    recClick(impressionId, contentId, position) {
      push({ type: 'rec_click', impression_id: impressionId, content_id: contentId, position });
      flush();
    },
    rate(contentId, score) {
      push({ type: 'rating', content_id: contentId, score });
      flush();
    },
    current() { return cur ? cur.id : null; },
    flush,
  };

  document.addEventListener('visibilitychange', () => {
    if (!cur) return;
    if (document.hidden) { if (cur.since !== null) { cur.accum += now() - cur.since; cur.since = null; } flush(true); }
    else cur.since = now();
  });
  window.addEventListener('pagehide', () => { if (cur) T.endView({}); flush(true); });

  // model-viewer: count user camera manipulation (throttled to 1 per 800 ms)
  document.addEventListener('camera-change', (e) => {
    if (e.detail && e.detail.source === 'user-interaction' && now() - lastCam > 800) {
      lastCam = now(); T.interaction('camera');
    }
  }, true);
  document.addEventListener('ar-status', (e) => {
    if (e.detail && e.detail.status === 'session-started') T.interaction('ar_enter');
  }, true);

  window.HGTracker = T;
})();
