/* Shared accessible navigation; works independently of the account service. */
(() => {
  'use strict';
  const header = document.querySelector('.site-header');
  const toggle = header?.querySelector('.menu-toggle');
  const nav = header?.querySelector('.main-nav');
  if (!toggle || !nav) return;
  const compact = window.matchMedia('(max-width: 1100px)');
  const setOpen = (open, restoreFocus = false) => {
    nav.classList.toggle('open', open);
    toggle.setAttribute('aria-expanded', String(open));
    toggle.setAttribute('aria-label', open ? 'Chiudi menu' : 'Apri menu');
    if (restoreFocus) toggle.focus();
  };
  toggle.addEventListener('click', () => setOpen(!nav.classList.contains('open')));
  nav.addEventListener('click', event => {
    if (event.target.closest('a')) setOpen(false);
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && compact.matches && nav.classList.contains('open')) {
      event.preventDefault();
      setOpen(false, true);
    }
  });
  document.addEventListener('pointerdown', event => {
    if (!header.contains(event.target) && nav.classList.contains('open')) setOpen(false);
  });
  header.addEventListener('focusout', event => {
    if (event.relatedTarget && !header.contains(event.relatedTarget) && nav.classList.contains('open')) setOpen(false);
  });
  compact.addEventListener('change', () => setOpen(false));
})();
