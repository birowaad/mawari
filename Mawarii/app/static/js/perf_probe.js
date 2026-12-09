/* HeritageGuide.AI technical performance probe.
 * For every model shown it records, per device:
 *   - model load time (ms) from src assignment to model-viewer 'load'
 *   - rendering frame rate over a 10 s window after load (mean, 5th percentile, min 1-s FPS)
 *   - AR: time from AR button press to session start, AR session duration,
 *         number of tracking losses (model-viewer 'ar-tracking' = not-tracking), placement failures
 *   - device info: user agent, cores, memory class, screen, DPR, WebXR immersive-ar support
 * Rows go to /api/perf and are exported via /admin/export/study/perf.
 * NOTE: motion-to-photon latency and spatial tracking error cannot be measured in
 * software on a phone; use the camera-based protocol (protocols/technical_measurement.md).
 */
(function () {
  let device = null;
  async function deviceInfo() {
    if (device) return device;
    let xr = null;
    try { xr = navigator.xr ? await navigator.xr.isSessionSupported('immersive-ar') : false; } catch (e) { xr = 'error'; }
    device = { ua: navigator.userAgent, cores: navigator.hardwareConcurrency || null,
               memory_gb: navigator.deviceMemory || null,
               screen: `${screen.width}x${screen.height}`, dpr: window.devicePixelRatio,
               webxr_ar: xr, lang: navigator.language };
    return device;
  }

  function send(model_id, metrics) {
    deviceInfo().then(d => fetch('/api/perf', { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' }, keepalive: true,
      body: JSON.stringify({ model_id, device: d, metrics }) }).catch(() => {}));
  }

  function sampleFps(ms) {
    return new Promise(resolve => {
      const frames = []; let last = performance.now(); const t0 = last;
      function tick(t) {
        frames.push(t - last); last = t;
        if (t - t0 < ms) requestAnimationFrame(tick);
        else {
          const dts = frames.slice(1).filter(x => x > 0);
          const fps = dts.map(x => 1000 / x).sort((a, b) => a - b);
          // 1-second windows
          let acc = 0, n = 0; const secs = [];
          dts.forEach(x => { acc += x; n++; if (acc >= 1000) { secs.push(n * 1000 / acc); acc = 0; n = 0; } });
          resolve({ fps_mean: +(1000 * dts.length / dts.reduce((a, b) => a + b, 0)).toFixed(2),
                    fps_p5: +(fps[Math.floor(fps.length * 0.05)] || 0).toFixed(2),
                    fps_min_1s: +(Math.min(...secs) || 0).toFixed(2), frames: dts.length,
                    window_ms: ms, hidden: document.hidden });
        }
      }
      requestAnimationFrame(tick);
    });
  }

  const P = {
    start(model_id, mv) {
      const t0 = performance.now();
      if (!mv) return (P._pending = { model_id, t0 });
      mv.addEventListener('load', async () => {
        const load_ms = Math.round(performance.now() - t0);
        await new Promise(r => setTimeout(r, 500));
        const fps = await sampleFps(10000);
        send(model_id, Object.assign({ kind: '3d_view', load_ms }, fps));
      }, { once: true });
      mv.addEventListener('error', e => send(model_id, { kind: 'load_error', detail: String(e.detail && e.detail.type) }));

      let arPress = null, arStart = null, losses = 0, failures = 0;
      const btn = mv.querySelector('[slot="ar-button"]');
      if (btn) btn.addEventListener('click', () => { arPress = performance.now(); });
      mv.addEventListener('ar-tracking', e => { if (e.detail.status === 'not-tracking') losses++; });
      mv.addEventListener('ar-status', e => {
        const st = e.detail.status;
        if (st === 'session-started') arStart = performance.now();
        if (st === 'failed') { failures++; send(model_id, { kind: 'ar_failed', ar_mode: mv.arMode || null }); }
        if (st === 'not-presenting' && arStart) {
          send(model_id, { kind: 'ar_session', ar_mode: mv.arMode || null,
                           time_to_ar_ms: arPress ? Math.round(arStart - arPress) : null,
                           ar_duration_s: +((performance.now() - arStart) / 1000).toFixed(1),
                           tracking_losses: losses, failures });
          arStart = null; losses = 0;
        }
      });
    },
    iframeLoaded(model_id) {
      if (P._pending && P._pending.model_id === model_id)
        send(model_id, { kind: 'sketchfab_iframe', load_ms: Math.round(performance.now() - P._pending.t0) });
      P._pending = null;
    },
  };
  window.HGPerf = P;
})();
