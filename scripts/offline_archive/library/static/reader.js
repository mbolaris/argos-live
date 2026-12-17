// Runs inside every book page. Tells the library what is open and keeps links offline.
(() => {
  'use strict';
  if (window.top === window) return;
  const post = message => window.parent.postMessage({library: 1, ...message}, '*');
  const here = () => {
    const match = location.pathname.match(/^\/content\/([^/]+)\/(.*)$/);
    return match && {book: decodeURIComponent(match[1]), path: decodeURIComponent(match[2])};
  };
  const announce = () => {
    const at = here();
    if (at) post({type: 'page', ...at, anchor: location.hash.slice(1), title: document.title});
  };
  const look = settings => {
    const root = document.documentElement;
    root.classList.toggle('argos-night', Boolean(settings.night));
    root.style.zoom = settings.zoom || '';
  };
  addEventListener('message', event => {
    if (event.source === window.parent && event.data && event.data.library === 1 && event.data.type === 'look') look(event.data);
  });
  document.addEventListener('click', event => {
    const link = event.target.closest && event.target.closest('a[href], area[href]');
    if (!link) return;
    const href = typeof link.href === 'string' ? link.href : '';
    if (!/^https?:/.test(href)) return;
    const url = new URL(href);
    if (url.origin === location.origin) {
      // Phone browsers show only the first page of a PDF inside another page.
      if (navigator.maxTouchPoints > 1 && /\.pdf$/i.test(url.pathname)) link.target = '_blank';
      else if (link.target && link.target !== '_self') link.target = '_self';
      return;
    }
    event.preventDefault();
    event.stopImmediatePropagation();
    post({type: 'outside', url: href, text: (link.textContent || '').trim().slice(0, 120)});
  }, true);
  document.addEventListener('keydown', event => {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    if (/^(INPUT|TEXTAREA|SELECT)$/.test(event.target.tagName) || event.target.isContentEditable) return;
    if (['/', 'r', 's', 'Escape'].includes(event.key)) {
      event.preventDefault();
      post({type: 'key', key: event.key});
    }
  });
  addEventListener('hashchange', announce);
  addEventListener('pageshow', announce);
  if (document.readyState === 'loading') addEventListener('DOMContentLoaded', announce); else announce();
})();
