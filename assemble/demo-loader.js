// Loads the 3D assembly demo (demo.js) where a page has a place for it, so the pages share one loader:
//
//   <div data-assembly-demo="full">Loading…</div>     the place the demo goes (full: all steps
//                                                     with a slider; short: a few captions)
//
// Include it as a classic script: <script src=".../assemble/demo-loader.js" defer></script>.
// Nothing is requested until that place comes near the screen: demo.js and three.js (from
// jsDelivr) load then, and the demo plays once it is in view. Where 3D can't be shown, or
// loading fails, the place is hidden and an "assemblydemo:unavailable" event tells the page.
(() => {
  // The import map names the three.js file and its hash: browsers that check import map
  // integrity refuse a changed file from jsDelivr. Recompute the hash (sha384, base64) when
  // bumping the version; parts/ pins the same file for its own 3D view.
  const THREE_URL = 'https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js';
  const THREE_HASH = 'sha384-61S/Nu32S3E5+n+KpCOTb2eRYps6fVKm+9Gz1QBvSePFthb46f063Aa/qe/lykFZ';
  const DEMO_URL = new URL('demo.js', document.currentScript.src).href;

  const stage = document.querySelector('[data-assembly-demo]');
  if (!stage) return;
  const full = stage.dataset.assemblyDemo !== 'short';
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const unavailable = () => { stage.hidden = true; stage.dispatchEvent(new CustomEvent('assemblydemo:unavailable', { bubbles: true })); };

  const probe = document.createElement('canvas');
  if (!(probe.getContext('webgl2') || probe.getContext('webgl'))) { unavailable(); return; }
  stage.hidden = false;       // until it loads, the place says it is loading (the page's own markup)

  const near = new IntersectionObserver(async ([e]) => {
    if (!e.isIntersecting) return;
    near.disconnect();
    try {
      // an import map must be in the page before the first module is imported
      const map = document.createElement('script'); map.type = 'importmap';
      map.textContent = JSON.stringify({ imports: { three: THREE_URL }, integrity: { [THREE_URL]: THREE_HASH } });
      document.head.append(map);
      const { mount } = await import(DEMO_URL);
      window.assemblyDemo = mount(stage, { captions: full ? 'full' : 'short', rate: full ? 1 : 1.25, autoplay: !still });
    } catch (err) { unavailable(); }
  }, { rootMargin: '600px' });
  near.observe(stage);
})();
