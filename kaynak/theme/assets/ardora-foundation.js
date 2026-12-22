/* Ardora Wellness: foundation script (Stage 1). No dependencies. Loaded with defer. */
(function () {
  'use strict';
  var root = document.documentElement;
  var body = document.body;
  root.classList.add('ardora-js');

  var reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var motionOff = body.classList.contains('ardora-motion--off');

  /* The cinematic intro is self-contained in snippets/ardora-intro.liquid (V9.1). */

  /* ---- Scroll reveal for [data-ardora-reveal] ---- */
  var revealOn = body.classList.contains('ardora-reveal-on') && !reduceMotion && !motionOff;
  var targets = document.querySelectorAll('[data-ardora-reveal]');
  if (revealOn && 'IntersectionObserver' in window && targets.length) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-revealed');
          io.unobserve(entry.target);
        }
      });
    }, { rootMargin: '0px 0px -8% 0px', threshold: 0.12 });
    targets.forEach(function (el) { io.observe(el); });
  } else {
    targets.forEach(function (el) { el.classList.add('is-revealed'); });
  }

  /* ---- Header: black state also when the Sense sticky header is set to "none" ---- */
  var ticking = false;
  var onScroll = function () {
    if (ticking) return;
    ticking = true;
    window.requestAnimationFrame(function () {
      body.classList.toggle('ardora-scrolled', window.scrollY > 24);
      ticking = false;
    });
  };
  window.addEventListener('scroll', onScroll, { passive: true });
  onScroll();
})();
