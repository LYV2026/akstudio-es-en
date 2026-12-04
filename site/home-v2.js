/* AK Studio — homepage v2.1 behaviour. Progressive enhancement: without this script every section,
   service description, video and gallery image is visible and usable. */
(function () {
  'use strict';
  var mq = function (q) { return window.matchMedia && window.matchMedia(q).matches; };

  // ---- mobile / tablet navigation (full-height panel, Escape closes, focus returns) ----
  var btn = document.querySelector('.hd-menu'), nav = document.getElementById('site-nav');
  var label = btn && btn.querySelector('.hd-menu-label');
  function setNav(open) {
    nav.classList.toggle('is-open', open);
    document.body.classList.toggle('nav-open', open);
    btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (label) label.textContent = open ? 'Cerrar' : 'Menú';
    if (open) { var first = nav.querySelector('a'); if (first) first.focus(); }
  }
  if (btn && nav) {
    btn.addEventListener('click', function () { setNav(!nav.classList.contains('is-open')); });
    nav.addEventListener('click', function (e) { if (e.target.closest('a')) setNav(false); });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && nav.classList.contains('is-open')) { setNav(false); btn.focus(); }
    });
    window.addEventListener('resize', function () { if (!mq('(max-width: 1180px)') && nav.classList.contains('is-open')) setNav(false); });
  }

  var y = document.getElementById('year'); if (y) y.textContent = new Date().getFullYear();

  // ---- hero video: desktop only; never with reduced motion or data saver; after the page is idle ----
  var video = document.querySelector('.hero-video'), toggle = document.querySelector('.hero-motion');
  var saveData = navigator.connection && (navigator.connection.saveData || /(^|-)2g/.test(navigator.connection.effectiveType || ''));
  if (video && !saveData && !mq('(prefers-reduced-motion: reduce)') && mq('(min-width: 1024px)')) {
    var start = function () {
      video.src = video.getAttribute('data-src-desktop');
      video.addEventListener('playing', function () { video.classList.add('is-playing'); if (toggle) toggle.hidden = false; }, { once: true });
      var p = video.play(); if (p && p.catch) p.catch(function () {});
    };
    window.addEventListener('load', function () { (window.requestIdleCallback || function (f) { return setTimeout(f, 1500); })(start, { timeout: 3000 }); });
    if (toggle) toggle.addEventListener('click', function () {
      var paused = video.paused; if (paused) video.play(); else video.pause();
      toggle.textContent = paused ? 'Pausar video' : 'Reproducir video';
      toggle.setAttribute('aria-pressed', paused ? 'false' : 'true');
    });
  }

  // ---- services: collapsed on small screens only ----
  if (mq('(max-width: 640px)')) document.querySelectorAll('.svc').forEach(function (d, i) { if (i > 0) d.open = false; });
  else document.querySelectorAll('.svc summary').forEach(function (s) { s.addEventListener('click', function (e) { e.preventDefault(); }); });

  // ---- gallery: swipe strip with buttons below 900 px ----
  var gal = document.getElementById('gallery'), ctl = document.querySelector('.gallery-controls'), items, sync;
  if (gal && ctl) {
    items = gal.querySelectorAll('.plate'); var pos = ctl.querySelector('.gallery-pos'), btns = ctl.querySelectorAll('.ctl');
    var current = function () {
      var c = gal.scrollLeft + gal.clientWidth / 2, best = 0, d = Infinity;
      items.forEach(function (it, i) { var m = it.offsetLeft + it.offsetWidth / 2; if (Math.abs(m - c) < d) { d = Math.abs(m - c); best = i; } });
      return best;
    };
    sync = function () { var i = current(); pos.textContent = i + 1; btns[0].disabled = i === 0; btns[1].disabled = i === items.length - 1; };
    var setup = function () { ctl.hidden = !mq('(max-width: 900px)'); if (!ctl.hidden) sync(); };
    btns.forEach(function (b) { b.addEventListener('click', function () {
      var i = Math.max(0, Math.min(items.length - 1, current() + Number(b.getAttribute('data-dir'))));
      items[i].scrollIntoView({ behavior: mq('(prefers-reduced-motion: reduce)') ? 'auto' : 'smooth', block: 'nearest', inline: 'center' });
    }); });
    gal.addEventListener('scroll', function () { window.requestAnimationFrame(sync); }, { passive: true });
    window.addEventListener('resize', setup); setup();
  }

  // ---- portfolio filter by status (built / design / concept / development) ----
  var filters = document.querySelectorAll('.pf-filter button'), empty = document.querySelector('.pf-empty');
  if (gal && filters.length) {
    filters.forEach(function (f) { f.addEventListener('click', function () {
      var want = f.getAttribute('data-filter'), shown = 0;
      filters.forEach(function (o) { o.setAttribute('aria-pressed', o === f ? 'true' : 'false'); });
      gal.querySelectorAll('.plate').forEach(function (p) { var ok = want === 'all' || p.getAttribute('data-status') === want; p.hidden = !ok; if (ok) shown++; });
      gal.classList.toggle('is-filtered', want !== 'all');
      gal.hidden = shown === 0; if (empty) empty.hidden = shown !== 0;
      if (ctl) { ctl.querySelector('.gallery-count').lastChild.textContent = ' / ' + shown; ctl.hidden = shown === 0 || !mq('(max-width: 900px)'); }
      items = gal.querySelectorAll('.plate:not([hidden])'); gal.scrollLeft = 0; if (typeof sync === 'function' && shown) sync();
    }); });
  }

  // ---- reels: show four, reveal the rest on request; load a video only when it is played ----
  var grid = document.getElementById('reel-grid'), more = document.querySelector('.reels-toggle');
  if (grid && more) {
    grid.classList.add('is-collapsed'); more.hidden = false; more.setAttribute('aria-expanded', 'false');
    more.addEventListener('click', function () {
      var collapsed = grid.classList.toggle('is-collapsed');
      more.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
      more.textContent = collapsed ? 'Ver los 11 videos' : 'Mostrar menos videos';
      if (!collapsed) { var f = grid.querySelector('.reel-more .reel-play'); if (f) f.focus(); }
    });
  }
  document.querySelectorAll('.reel-play').forEach(function (b) {
    b.addEventListener('click', function () {
      var v = document.createElement('video');
      v.src = b.getAttribute('data-video'); v.controls = true; v.playsInline = true; v.autoplay = true; v.preload = 'auto';
      var cap = b.parentElement.querySelector('figcaption'); if (cap) v.setAttribute('aria-label', cap.textContent);
      b.replaceWith(v); v.focus();
    });
  });
})();
