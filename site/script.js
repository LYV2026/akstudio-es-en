const header = document.querySelector('.site-header');
const menuToggle = document.querySelector('.menu-toggle');
const nav = document.querySelector('.site-nav');
const navLinks = Array.from(document.querySelectorAll('.site-nav a'));
const sections = Array.from(document.querySelectorAll('main section[id]'));
const revealElements = Array.from(document.querySelectorAll('.reveal'));
const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

function updateHeaderOnScroll() {
  if (!header) return;
  header.classList.toggle('scrolled', window.scrollY > 20);
}
window.addEventListener('scroll', updateHeaderOnScroll, { passive: true });
updateHeaderOnScroll();

if (menuToggle && nav) {
  menuToggle.addEventListener('click', () => {
    const isExpanded = menuToggle.getAttribute('aria-expanded') === 'true';
    menuToggle.setAttribute('aria-expanded', String(!isExpanded));
    nav.classList.toggle('open');
  });

  navLinks.forEach((link) => {
    link.addEventListener('click', () => {
      nav.classList.remove('open');
      menuToggle.setAttribute('aria-expanded', 'false');
    });
  });
}

if (!prefersReducedMotion) {
  const revealObserver = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) entry.target.classList.add('is-visible');
      });
    },
    { threshold: 0.18 }
  );
  revealElements.forEach((el) => revealObserver.observe(el));
} else {
  revealElements.forEach((el) => el.classList.add('is-visible'));
}

const activeObserver = new IntersectionObserver(
  (entries) => {
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      const id = entry.target.getAttribute('id');
      navLinks.forEach((link) => link.classList.toggle('active', link.getAttribute('href') === `#${id}`));
    });
  },
  { threshold: 0.55 }
);
sections.forEach((section) => activeObserver.observe(section));

const heroBgVideo = document.querySelector('.hero-bg-video');
if (heroBgVideo) {
  const tryPlay = () => heroBgVideo.play().catch(() => {});
  heroBgVideo.addEventListener('canplay', tryPlay, { once: true });
  tryPlay();
}

const yearEl = document.getElementById('year');
if (yearEl) yearEl.textContent = String(new Date().getFullYear());

// --- Language switch (ES / EN / RU) ---
const langButtons = Array.from(document.querySelectorAll('.lang-btn'));
const i18nElements = Array.from(document.querySelectorAll('[data-i18n]'));
const i18nAttrElements = Array.from(document.querySelectorAll('[data-i18n-attr]'));

const pageLang = document.documentElement.getAttribute('data-page-lang');

function applyLanguage(lang) {
  const dict = (typeof translations !== 'undefined' && translations[lang]) || {};

  i18nElements.forEach((el) => {
    const key = el.getAttribute('data-i18n');
    if (!dict[key]) return;
    // Preserve any nested elements (e.g. inputs inside labels, links inside paragraphs)
    // by only replacing the element's own leading/trailing text, unless it has no children.
    if (el.children.length === 0) {
      el.textContent = dict[key];
    } else {
      // Replace just the first text node, keep child elements intact
      const firstTextNode = Array.from(el.childNodes).find((n) => n.nodeType === Node.TEXT_NODE);
      if (firstTextNode) {
        firstTextNode.textContent = dict[key];
      } else {
        el.insertBefore(document.createTextNode(dict[key]), el.firstChild);
      }
    }
  });

  i18nAttrElements.forEach((el) => {
    const [attr, key] = el.getAttribute('data-i18n-attr').split(':');
    if (dict[key]) el.setAttribute(attr, dict[key]);
  });

  document.documentElement.setAttribute('lang', lang);
  // Keep the browser title and description in sync with the selected language.
  // Páginas con versión propia por idioma ya traen título/descripción correctos en el HTML.
  if (!pageLang && dict['meta.title'] && !document.querySelector('title[data-i18n]')) document.title = dict['meta.title'];
  const descriptionMeta = document.querySelector('meta[name="description"]');
  if (!pageLang && descriptionMeta && dict['meta.description'] && !descriptionMeta.hasAttribute('data-i18n-attr')) descriptionMeta.setAttribute('content', dict['meta.description']);

  // Switch complete long-form article content (ES / EN / RU).
  document.querySelectorAll('[data-article-lang]').forEach((section) => {
    section.hidden = section.getAttribute('data-article-lang') !== lang;
  });
  langButtons.forEach((btn) => btn.classList.toggle('active', btn.getAttribute('data-lang') === lang));
  window.localStorage.setItem('akstudio-lang', lang);
}

langButtons.forEach((btn) => {
  btn.addEventListener('click', (ev) => {
    const target = btn.getAttribute('data-href');
    const lang = btn.getAttribute('data-lang');
    // Si la página tiene URL propia por idioma, se navega a esa URL (indexable por Google).
    if (pageLang && target) {
      ev.stopImmediatePropagation();
      try { window.localStorage.setItem('akstudio-lang', lang); } catch (e) {}
      if (lang !== pageLang) window.location.href = target + window.location.hash;
      return;
    }
    applyLanguage(lang);
  });
});

const savedLang = window.localStorage.getItem('akstudio-lang');
const navLang = (navigator.language || 'es').toLowerCase();
let browserLang = 'es';
if (navLang.startsWith('ru')) browserLang = 'ru';
else if (navLang.startsWith('en')) browserLang = 'en';
const initialLang = pageLang || ((savedLang && ['es','en','ru'].includes(savedLang)) ? savedLang : browserLang);
applyLanguage(initialLang);


// --- Homepage intro splash ---
const splashScreen = document.getElementById('splash-screen');
if (splashScreen) {
  document.documentElement.style.overflow = 'hidden';
  window.addEventListener('load', () => {
    window.setTimeout(() => {
      splashScreen.classList.add('is-hidden');
      document.documentElement.style.overflow = '';
      window.setTimeout(() => splashScreen.remove(), 500);
    }, 1500);
  }, { once: true });
}

// Preserve selected language across the process and costs detail links.
const akInternalPages=new Set(['orientacion','estudios-preliminares','anteproyecto','planos-constructivos','presupuesto','programacion','direccion-obra','administracion','honorarios-costos']);
function akProcessLinkLocale(){const lang=localStorage.getItem('akstudio-lang')||'es';document.querySelectorAll('a[href]').forEach(a=>{const href=a.getAttribute('href');if(!href||href.startsWith('#')||href.includes('://'))return;const m=href.match(/^\/?(?:(?:en|ru)\/)?([a-z-]+)\.html$/);if(!m||!akInternalPages.has(m[1]))return;a.setAttribute('href',(lang==='es'?'':'/'+lang+'/')+m[1]+'.html')});}
document.querySelectorAll('.lang-btn').forEach(b=>b.addEventListener('click',()=>queueMicrotask(akProcessLinkLocale)));
akProcessLinkLocale();
