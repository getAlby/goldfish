// Loads the 3D assembly demo (demo.js) where a page asks for it, so the pages share one loader:
//
//   <div data-assembly-demo="full" hidden></div>      the place the demo goes (full: all steps
//                                                     with a slider; short: a few captions)
//   <button data-assembly-demo-button>                optional: load on this click (the assemble
//                                                     page). Without one, the demo loads when its
//                                                     place comes near the screen and plays once
//                                                     it is in view (the landing page).
//
// Include it as a classic script: <script src=".../assemble/demo-loader.js" defer></script>.
// Nothing is requested until the click or the scroll: three.js then comes from jsDelivr.
// Where 3D can't be shown, or loading fails, the place stays hidden.
(() => {
  // The import map names the three.js file and its hash: browsers that check import map
  // integrity refuse a changed file from jsDelivr. Recompute the hash (sha384, base64) when
  // bumping the version; parts/ pins the same file for its own 3D view.
  const THREE_URL = 'https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js';
  const THREE_HASH = 'sha384-61S/Nu32S3E5+n+KpCOTb2eRYps6fVKm+9Gz1QBvSePFthb46f063Aa/qe/lykFZ';
  const DEMO_URL = new URL('demo.js', document.currentScript.src).href;

  const stage = document.querySelector('[data-assembly-demo]');
  if (!stage) return;
  const button = document.querySelector('[data-assembly-demo-button]');
  const full = stage.dataset.assemblyDemo !== 'short';
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches;

  const probe = document.createElement('canvas');
  const can3d = !!(probe.getContext('webgl2') || probe.getContext('webgl'));

  let mapped = false;
  async function load() {
    if (!mapped) {       // an import map must be in the page before the first module is imported
      const map = document.createElement('script'); map.type = 'importmap';
      map.textContent = JSON.stringify({ imports: { three: THREE_URL }, integrity: { [THREE_URL]: THREE_HASH } });
      document.head.append(map); mapped = true;
    }
    const { mount } = await import(DEMO_URL);
    return mount;
  }

  if (button) {
    const label = button.textContent;
    button.addEventListener('click', async () => {
      if (!can3d) { button.disabled = true; button.textContent = 'This browser can’t show 3D'; return; }
      button.disabled = true; button.textContent = 'Loading…';
      try {
        const mount = await load();
        stage.hidden = false;
        const demo = window.assemblyDemo = mount(stage, { captions: full ? 'full' : 'short' });
        (button.closest('[data-assembly-demo-actions]') || button).hidden = true;
        if (!still) demo.play();
      } catch (e) {
        stage.hidden = true; button.disabled = false; button.textContent = 'Couldn’t load the demo. Try again';
        setTimeout(() => { if (!button.disabled) button.textContent = label; }, 4000);
      }
    });
    return;
  }

  stage.hidden = !can3d;      // until it loads, the place says it is loading (the page's own markup)
  if (!can3d) return;
  const near = new IntersectionObserver(async ([e]) => {
    if (!e.isIntersecting) return;
    near.disconnect();
    try {
      const mount = await load();
      window.assemblyDemo = mount(stage, { captions: full ? 'full' : 'short', rate: full ? 1 : 1.25, autoplay: !still });
    } catch (err) { stage.hidden = true; }
  }, { rootMargin: '600px' });
  near.observe(stage);
})();
