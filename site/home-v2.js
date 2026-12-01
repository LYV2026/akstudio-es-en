/* AK Studio — homepage v2 behaviour. Progressive: the page is complete without this script. */
(function () {
  'use strict';
  // mobile menu
  var btn = document.querySelector('.hd-menu'), nav = document.getElementById('site-nav');
  if (btn && nav) {
    btn.addEventListener('click', function () {
      var open = nav.classList.toggle('is-open');
      btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
    nav.addEventListener('click', function (e) {
      if (e.target.closest('a')) { nav.classList.remove('is-open'); btn.setAttribute('aria-expanded', 'false'); }
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && nav.classList.contains('is-open')) { nav.classList.remove('is-open'); btn.setAttribute('aria-expanded', 'false'); btn.focus(); }
    });
  }

  // footer year
  var y = document.getElementById('year'); if (y) y.textContent = new Date().getFullYear();

  // hero video: desktop only, never with reduced motion or data saver, loaded after the page is idle
  var video = document.querySelector('.hero-video'), toggle = document.querySelector('.hero-motion');
  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var saveData = navigator.connection && (navigator.connection.saveData || /2g/.test(navigator.connection.effectiveType || ''));
  var wide = window.matchMedia && window.matchMedia('(min-width: 1024px)').matches;
  if (video && !reduce && !saveData && wide) {
    var start = function () {
      video.src = video.getAttribute('data-src-desktop');
      video.addEventListener('playing', function () { video.classList.add('is-playing'); if (toggle) toggle.hidden = false; }, { once: true });
      var p = video.play(); if (p && p.catch) p.catch(function () {});
    };
    window.addEventListener('load', function () {
      (window.requestIdleCallback || function (f) { return setTimeout(f, 1500); })(start, { timeout: 3000 });
    });
    if (toggle) toggle.addEventListener('click', function () {
      if (video.paused) { video.play(); toggle.textContent = 'Pausar video'; toggle.setAttribute('aria-pressed', 'false'); }
      else { video.pause(); toggle.textContent = 'Reproducir video'; toggle.setAttribute('aria-pressed', 'true'); }
    });
  }

  // reels: replace the poster with a player only when the visitor asks for it
  document.querySelectorAll('.reel-play').forEach(function (b) {
    b.addEventListener('click', function () {
      var v = document.createElement('video');
      v.src = b.getAttribute('data-video'); v.controls = true; v.playsInline = true; v.autoplay = true; v.preload = 'auto';
      var cap = b.parentElement.querySelector('figcaption'); if (cap) v.setAttribute('aria-label', cap.textContent);
      b.replaceWith(v); v.focus();
    });
  });
})();
