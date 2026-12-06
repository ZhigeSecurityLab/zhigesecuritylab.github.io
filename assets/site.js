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
    if (meta) meta.content = dark ? '#161f1c' : '#f7f8f6';
  }
  applyTheme(preference || timeTheme());
  // Follow the visitor's local clock until they choose a mode themselves.
  setInterval(function () {
    if (!preference) applyTheme(timeTheme());
  }, 60000);

  function loadCounter() {
    var counter = document.getElementById('busuanzi_value_site_pv');
    if (!counter) return;
    var group = counter.closest('.visit-counter');
    var originalTitle = group.title;
    var canonical = document.querySelector('link[rel="canonical"]');
    // Only the canonical production host counts; previews never pollute totals.
    if (!canonical || location.protocol !== 'https:' || location.hostname !== new URL(canonical.href).hostname) {
      group.title = root.lang === 'zh-CN' ? '访问量仅在正式网站统计' : 'Views are counted on the published website';
      return;
    }
    counter.textContent = '…';
    var finished = false;
    var timeout;
    var observer = new MutationObserver(function () {
      if (finished) return;
      var value = counter.textContent.trim();
      if (/^\d+$/.test(value)) {
        finished = true;
        observer.disconnect();
        clearTimeout(timeout);
        counter.textContent = Number(value).toLocaleString(root.lang);
        group.dataset.status = 'ready';
        group.title = originalTitle;
      }
    });
    function unavailable() {
      if (finished) return;
      clearTimeout(timeout);
      counter.textContent = '—';
      group.dataset.status = 'unavailable';
      group.title = root.lang === 'zh-CN' ? '统计服务暂时无法连接，请稍后重试' : 'The counter is temporarily unavailable';
    }
    observer.observe(counter, {childList:true, subtree:true, characterData:true});
    timeout = setTimeout(unavailable, 12000);
    var script = document.createElement('script');
    script.src = 'https://busuanzi.ibruce.info/busuanzi/2.3/busuanzi.pure.mini.js';
    script.async = true;
    script.onerror = unavailable;
    document.head.appendChild(script);
  }

  document.addEventListener('DOMContentLoaded', function () {
    applyTheme(root.dataset.theme);
    var button = document.querySelector('[data-theme-toggle]');
    if (button) button.addEventListener('click', function () {
      preference = root.dataset.theme === 'dark' ? 'light' : 'dark';
      try { sessionStorage.setItem('zhige-theme', preference); } catch (_) {}
      applyTheme(preference);
    });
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
  year.addEventListener('change',update);changeKind(kind);
 });
}());
