/* Theme runs before CSS to avoid a flash; counter runs after the page is ready. */
(function () {
  'use strict';
  var root = document.documentElement;
  var preference = null;
  function timeTheme() {
    // The lab is in Nanjing; use its clock even when a browser runs in UTC.
    var hour;
    try {
      hour = Number(new Intl.DateTimeFormat('en-GB', {timeZone:'Asia/Shanghai', hour:'2-digit', hourCycle:'h23'}).format(new Date()));
    } catch (_) {
      hour = new Date().getHours();
    }
    return hour >= 7 && hour < 19 ? 'light' : 'dark';
  }
  try {
    var saved = sessionStorage.getItem('zhige-theme');
    if (saved === 'light' || saved === 'dark') preference = saved;
  } catch (_) { /* Storage may be disabled; switching still works for this page. */ }

  function applyTheme(theme) {
    root.dataset.theme = theme;
    var dark = theme === 'dark';
    var zh = root.lang === 'zh-CN';
    var button = document.querySelector('[data-theme-toggle]');
    if (button) {
      button.hidden = false;
      button.setAttribute('aria-label', zh ? (dark ? '切换至日间模式' : '切换至夜间模式') : (dark ? 'Switch to day mode' : 'Switch to night mode'));
      button.querySelector('[data-theme-label]').textContent = zh ? (dark ? '日间模式' : '夜间模式') : (dark ? 'Day mode' : 'Night mode');
    }
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = dark ? '#001c42' : '#ffffff';
  }
  applyTheme(preference || timeTheme());
  // Follow the visitor's local clock until they choose a mode themselves.
  setInterval(function () {
    if (!preference) applyTheme(timeTheme());
  }, 60000);

  async function loadCounter() {
    var counter = document.getElementById('site-views');
    var canonical = document.querySelector('link[rel="canonical"]');
    if (!counter || !canonical) return;
    var group = counter.closest('.visit-counter');
    var zh = root.lang === 'zh-CN';
    if (location.protocol !== 'https:' || location.origin !== new URL(canonical.href).origin) {
      group.title = zh ? '访问量仅在正式网站统计' : 'Views are counted on the published website';
      return;
    }

    // Historical baseline of 1,800 PV supplied by the lab owner on 2026-12-12.
    // Vercount started at zero. Keep its new views in addition to this baseline.
    var historicalMinimum = 1800;
    var cacheKey = 'zhige-vercount-site-pv';
    var cached = 0;
    try { cached = Number(localStorage.getItem(cacheKey)); } catch (_) {}
    if (!Number.isSafeInteger(cached) || cached < 0) cached = 0;
    var title = group.title;
    function display(views, status) {
      counter.textContent = (historicalMinimum + views).toLocaleString(root.lang) + '+';
      group.dataset.status = status;
      group.title = (status === 'ready' ? '' : (zh ? '最近可核实的记录。' : 'Last verified count. ')) + title;
    }
    display(cached, 'cached');

    // Record one view per page load. Never retry a write after a timeout.
    var controller = new AbortController();
    var timer = setTimeout(function () { controller.abort(); }, 5500);
    try {
      var response = await fetch('https://events.vercount.one/api/v2/log', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({url: canonical.href, isNewUv: !cached}),
        signal: controller.signal, credentials: 'omit', referrerPolicy: 'origin'
      });
      if (!response.ok) throw new Error('Counter unavailable');
      var result = await response.json();
      var count = result.data && result.data.site_pv;
      if (result.status !== 'success' || !Number.isSafeInteger(count) || count < 1 || count < cached) {
        throw new Error('Invalid count');
      }
      display(count, 'ready');
      try { localStorage.setItem(cacheKey, String(count)); } catch (_) {}
    } catch (_) {
      display(cached, 'unavailable');
    } finally {
      clearTimeout(timer);
    }
  }

  document.addEventListener('DOMContentLoaded', function () {
    applyTheme(root.dataset.theme);
    var button = document.querySelector('[data-theme-toggle]');
    if (button) button.addEventListener('click', function () {
      preference = root.dataset.theme === 'dark' ? 'light' : 'dark';
      try { sessionStorage.setItem('zhige-theme', preference); } catch (_) {}
      applyTheme(preference);
    });
    var toggle = document.querySelector('.nav-toggle');
    var sidebar = document.querySelector('.sidebar');
    var people = sidebar.querySelector('.people-menu');
    var navigation = document.getElementById('navigation');
    function setMenu(open) {
      toggle.setAttribute('aria-expanded', String(open));
      sidebar.classList.toggle('menu-open', open);
      if (!open) people.open = false;
    }
    toggle.hidden = false;
    toggle.addEventListener('click', function () {
      var opening = toggle.getAttribute('aria-expanded') !== 'true';
      setMenu(opening);
      if (opening) navigation.querySelector('a').focus();
    });
    document.addEventListener('keydown', function (event) {
      if (event.key !== 'Escape') return;
      if (people.open) {
        people.open = false;
        people.querySelector('summary').focus();
      } else if (sidebar.classList.contains('menu-open')) {
        setMenu(false);
        toggle.focus();
      }
    });
    document.addEventListener('click', function (event) {
      if (!sidebar.contains(event.target)) setMenu(false);
    });
    window.matchMedia('(max-width: 840px)').addEventListener('change', function () {
      setMenu(false);
    });
    var tabs = document.querySelector('.people-tabs');
    if (tabs) {
      var categories = document.createElement('select');
      categories.setAttribute('aria-label', tabs.getAttribute('aria-label'));
      tabs.querySelectorAll('a').forEach(function (link) {
        categories.add(new Option(link.textContent, link.href, false, link.hasAttribute('aria-current')));
      });
      categories.addEventListener('change', function () {
        window.location.assign(categories.value);
      });
      tabs.appendChild(categories);
    }
    loadCounter();
  });
}());

/* Keep the desktop lab name and affiliation on one line without overflowing. */
(function () {
  function fitHomeTitle() {
    var title = document.querySelector('#about h1');
    if (!title) return;
    title.style.removeProperty('font-size');
    if (window.matchMedia('(max-width:680px)').matches) return;
    var available = title.clientWidth;
    var range = document.createRange();
    range.selectNodeContents(title);
    var width = range.getBoundingClientRect().width;
    if (width > available && available > 0) {
      var size = parseFloat(getComputedStyle(title).fontSize);
      title.style.fontSize = (size * available / width * 0.99) + 'px';
    }
  }
  document.addEventListener('DOMContentLoaded', function () {
    fitHomeTitle();
    if (document.fonts) document.fonts.ready.then(fitHomeTitle);
    window.addEventListener('resize', fitHomeTitle);
  });
}());

(function(){
 document.addEventListener('DOMContentLoaded',function(){
  var browser=document.querySelector('.publication-browser');if(!browser)return;
  var buttons=Array.from(browser.querySelectorAll('[data-paper-kind]'));
  var year=browser.querySelector('.publication-year');
  var allLabel=year.options[0].textContent;
  var papers=Array.from(browser.querySelectorAll('.publication[data-kind]'));
  var groups=Array.from(browser.querySelectorAll('.publication-year-group'));
  var kind='conference';
  function update(){
   var count=0;
   groups.forEach(function(group){var visible=0;group.querySelectorAll('.publication').forEach(function(p){p.hidden=p.dataset.kind!==kind||(year.value!=='all'&&year.value!==group.dataset.year);if(!p.hidden)visible++;});group.hidden=visible===0;count+=visible;});
   browser.querySelector('.publication-filter-empty').hidden=count>0;
  }
  function changeKind(next){
   var priorYear=year.value;kind=next;
   buttons.forEach(function(b){b.setAttribute('aria-pressed',String(b.dataset.paperKind===kind));});
   year.replaceChildren(new Option(allLabel,'all'));
   groups.forEach(function(group){if(Array.from(group.querySelectorAll('.publication')).some(function(p){return p.dataset.kind===kind;}))year.add(new Option(group.dataset.year,group.dataset.year));});
   year.value=Array.from(year.options).some(function(o){return o.value===priorYear;})?priorYear:'all';
   update();
  }
  buttons.forEach(function(b){b.addEventListener('click',function(){changeKind(b.dataset.paperKind);});});
  year.addEventListener('change',update);
  changeKind(location.hash === '#journal' ? 'journal' : kind);
 });
}());
