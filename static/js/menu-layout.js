(function () {
  'use strict';
  var root = document.documentElement, suffix = root.dataset.preferenceSuffix || ':guest';
  var defaults = {layout:'side', position:'left', labels:'always', indicator:'pill', state:'remember'};
  function read(k) { try { return localStorage.getItem('dogger:layout:' + k + suffix) || defaults[k]; } catch (_) { return defaults[k]; } }
  function write(k,v) { try { localStorage.setItem('dogger:layout:' + k + suffix,v); } catch (_) {} }
  var nav = document.getElementById('sidebarNav'), sideSlot = document.getElementById('menuSideSlot'), topSlot = document.getElementById('menuNavSlot');
  var account = document.querySelector('.topbar-account'), accountSlot = document.getElementById('menuAccountSlot'), sideAccount = document.getElementById('menuSideAccount');
  var roleSlot = document.getElementById('sidebarRoleSlot'), topRoleSlot = document.getElementById('topbarRoleSlot');
  var roleButton = roleSlot && roleSlot.querySelector('.rol-cambio-btn');
  if (!nav || !account || !sideSlot || !topSlot || !accountSlot || !sideAccount) return;
  var brand = document.querySelector('.sidebar-top'), side = document.getElementById('sidebar'), topbar = document.querySelector('.topbar-top');
  var desktop = matchMedia('(min-width:1081px)');
  function restoreMenuGroups() {
    nav.querySelectorAll('.menu-group-dropdown').forEach(function (dropdown) {
      var group = dropdown.parentElement;
      dropdown.querySelectorAll('.sidebar-link').forEach(function (link) { group.insertBefore(link, dropdown); });
      dropdown.remove();
    });
    nav.classList.remove('menu-groups-collapsed');
  }
  function fitMenuGroups() {
    restoreMenuGroups();
    if (!desktop.matches || root.dataset.menuLayout !== 'side-user' || !topSlot.clientWidth) return;
    var groups = Array.prototype.slice.call(nav.querySelectorAll('.sidebar-group:not(.sidebar-help-group)'));
    var required = groups.reduce(function (total, group) { return total + group.getBoundingClientRect().width + 8; }, 0);
    if (required <= topSlot.clientWidth) return;
    groups.forEach(function (group) {
      var links = Array.prototype.slice.call(group.querySelectorAll(':scope > .sidebar-link'));
      var visible = links.filter(function (link) { return !link.hidden; });
      if (visible.length < 2) return;
      var dropdown = document.createElement('details'), summary = document.createElement('summary'), panel = document.createElement('div');
      dropdown.className = 'menu-group-dropdown';
      summary.textContent = (group.querySelector('.sidebar-group-title') || {}).textContent || 'Opciones';
      panel.className = 'menu-group-panel';
      if (visible.some(function (link) { return link.classList.contains('is-active'); })) dropdown.classList.add('has-active');
      links.forEach(function (link) { panel.appendChild(link); });
      dropdown.appendChild(summary); dropdown.appendChild(panel); group.appendChild(dropdown);
      dropdown.addEventListener('toggle', function () {
        if (dropdown.open) nav.querySelectorAll('.menu-group-dropdown[open]').forEach(function (other) { if (other !== dropdown) other.open = false; });
      });
    });
    nav.classList.add('menu-groups-collapsed');
  }
  var fitTimer;
  window.addEventListener('resize', function () { clearTimeout(fitTimer); fitTimer = setTimeout(fitMenuGroups, 100); });
  document.addEventListener('click', function (event) { nav.querySelectorAll('.menu-group-dropdown[open]').forEach(function (dropdown) { if (!dropdown.contains(event.target)) dropdown.open = false; }); });
  document.addEventListener('keydown', function (event) { if (event.key === 'Escape') nav.querySelectorAll('.menu-group-dropdown[open]').forEach(function (dropdown) { dropdown.open = false; dropdown.querySelector('summary').focus(); }); });
  var search = document.querySelector('[data-global-search]'), searchToggle = search && search.querySelector('.global-search-toggle');
  function topSearch() { return desktop.matches && root.dataset.menuLayout === 'side-user'; }
  function openSearch(open) {
    if (!search || !searchToggle) return;
    search.classList.toggle('is-menu-search-open', open);
    searchToggle.setAttribute('aria-expanded', String(open));
    if (open) search.querySelector('[data-global-search-input]').focus();
    else { var results = search.querySelector('[data-global-search-results]'); if (results) results.hidden = true; }
  }
  if (searchToggle) searchToggle.addEventListener('click', function () { openSearch(!search.classList.contains('is-menu-search-open')); });
  document.addEventListener('keydown', function (event) {
    if (topSearch() && (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') openSearch(true);
    if (topSearch() && event.key === 'Escape' && search && search.classList.contains('is-menu-search-open')) { openSearch(false); searchToggle.focus(); }
  }, true);
  document.addEventListener('click', function (event) { if (search && !search.contains(event.target)) openSearch(false); });
  var headerToggle = document.getElementById('pageHeaderToggle'), headerRow = document.getElementById('pageHeaderRow');
  var headerCollapsed = false;
  try { headerCollapsed = localStorage.getItem('dogger:layout:header-collapsed' + suffix) === '1'; } catch (_) {}
  function syncPageHeader(inverted) {
    if (!headerToggle || !headerRow) return;
    var collapsed = desktop.matches && headerCollapsed;
    headerRow.hidden = collapsed;
    headerToggle.setAttribute('aria-expanded', String(!collapsed));
    headerToggle.setAttribute('aria-label', collapsed ? 'Desplegar encabezado de página' : 'Plegar encabezado de página');
    headerToggle.title = headerToggle.getAttribute('aria-label');
  }
  if (headerToggle && headerRow) headerToggle.addEventListener('click', function () {
    headerCollapsed = !headerCollapsed;
    try { localStorage.setItem('dogger:layout:header-collapsed' + suffix, headerCollapsed ? '1' : '0'); } catch (_) {}
    syncPageHeader(desktop.matches && root.dataset.menuLayout === 'side-user');
  });
  function apply() {
    var inverted = desktop.matches && root.dataset.menuLayout === 'side-user';
    syncPageHeader(inverted);
    (inverted ? topSlot : sideSlot).appendChild(nav);
    if (roleButton && topRoleSlot) (inverted ? topRoleSlot : roleSlot).appendChild(roleButton);
    accountSlot.appendChild(account);
    if (brand && side && topbar) { if (inverted) topbar.insertBefore(brand, topSlot); else side.insertBefore(brand, side.firstChild); }
    fitMenuGroups();
    document.querySelectorAll('[data-menu-setting="position"], [data-menu-setting="state"]').forEach(function(el) { el.disabled = root.dataset.menuLayout === 'side-user'; });
    nav.querySelectorAll('.sidebar-link').forEach(function(link) {
      if (inverted) link.removeAttribute('title');
      else if (!link.title) link.title = link.dataset.title || link.textContent.trim();
    });
  }
  function set(k,v) { root.setAttribute('data-menu-' + k,v); write(k,v); if (k === 'state' && v !== 'remember') { root.dataset.navcompact = v === 'collapsed' ? '1' : '0'; try { localStorage.setItem('dogger:pv:navcompact'+suffix,root.dataset.navcompact); } catch (_) {} } apply(); }
  function sync() {
    document.querySelectorAll('[name="menuLayout"]').forEach(function(el) { el.checked = el.value === read('layout'); });
    document.querySelectorAll('[data-menu-setting]').forEach(function(el) { el.value = read(el.dataset.menuSetting); });
  }
  var timer;
  function feedback() { var toast=document.getElementById('profileToast'); if (!toast) return; toast.textContent='Distribuci\u00f3n guardada'; toast.classList.add('show'); clearTimeout(timer); timer=setTimeout(function(){toast.classList.remove('show');},1800); }
  document.querySelectorAll('[name="menuLayout"]').forEach(function(el) { el.addEventListener('change',function(){ if(el.checked){set('layout',el.value);feedback();} }); });
  document.querySelectorAll('[data-menu-setting]').forEach(function(el) { el.addEventListener('change',function(){set(el.dataset.menuSetting,el.value);feedback();}); });
  var reset=document.getElementById('menuLayoutReset'); if(reset) reset.addEventListener('click',function(){Object.keys(defaults).forEach(function(k){set(k,defaults[k]);}); root.dataset.navcompact='0'; try {localStorage.setItem('dogger:pv:navcompact'+suffix,'0');} catch (_) {} sync(); feedback();});
  desktop.addEventListener('change',apply);
  document.addEventListener('keydown',function(e){if(e.ctrlKey && !e.altKey && !e.metaKey && e.key.toLowerCase()==='b' && desktop.matches && !/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)){e.preventDefault(); var edge=document.getElementById('sidebarEdge'); if(edge) edge.click();}});
  var details = document.getElementById('menuDesktopSettings');
  if (details) details.open = desktop.matches;
  sync(); apply();
})();
