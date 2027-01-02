(function () {
  // Search boxes: show the clear button only when there is text.
  document.querySelectorAll('.search').forEach(function (form) {
    var input = form.querySelector('input'), clear = form.querySelector('.search-clear');
    function update() { clear.hidden = !input.value; }
    input.addEventListener('input', update);
    clear.addEventListener('click', function () {
      input.value = '';
      update();
      input.focus();
      input.dispatchEvent(new Event('input', { bubbles: true }));
    });
    update();
  });

  // A product photo that fails to load (the shop has deleted it) becomes a
  // tidy "Photo coming soon" tile instead of a broken image and its alt text.
  function photoFailed(img) {
    // A logo in a <picture> whose WebP version failed: drop the WebP and use the PNG fallback.
    var pic = img.parentNode && img.parentNode.tagName === 'PICTURE' && img.parentNode;
    if (pic && pic.querySelector('source')) {
      Array.prototype.forEach.call(pic.querySelectorAll('source'), function (s) { s.remove(); });
      img.src = img.getAttribute('src');
      return;
    }
    // A resized copy from the image cache failed: try the shop's original photo once.
    var cached = img.src.indexOf('https://wsrv.nl/') === 0 && /[?&]url=([^&]+)/.exec(img.src);
    if (cached) { img.src = decodeURIComponent(cached[1]); return; }
    var box = img.closest('.thumb, .product-image');
    if (box) box.classList.add('noimg');
  }
  document.addEventListener('error', function (e) {
    if (e.target.tagName === 'IMG') photoFailed(e.target);
  }, true);
  // Photos that had already failed before this script ran.
  document.querySelectorAll('.thumb img, .product-image img, picture img').forEach(function (img) {
    if (img.complete && img.naturalWidth === 0 && img.getAttribute('src')) photoFailed(img);
  });

  // Product rails: arrow buttons.
  document.querySelectorAll('.rail-section').forEach(function (s) {
    var rail = s.querySelector('.rail');
    s.querySelectorAll('.rail-btn').forEach(function (b) {
      b.addEventListener('click', function () {
        rail.scrollBy({ left: Number(b.dataset.dir) * rail.clientWidth * 0.8, behavior: 'smooth' });
      });
    });
  });

  // Filter sheet: one "Filter" button opens it; active filters show as removable chips.
  var sheet = document.getElementById('filter-sheet');
  var sheetUI = null;
  if (sheet) {
    var opener = document.getElementById('open-filters'), badge = document.getElementById('filter-badge');
    var activeRow = document.getElementById('active-filters'), done = document.getElementById('sheet-done');
    var clearAll = document.getElementById('sheet-clear'), onClear = function () {};
    opener.addEventListener('click', function () { sheet.showModal(); });
    document.getElementById('sheet-close').addEventListener('click', function () { sheet.close(); });
    done.addEventListener('click', function () { sheet.close(); });
    sheet.addEventListener('click', function (e) { if (e.target === sheet) sheet.close(); });
    clearAll.addEventListener('click', function () { onClear(); });
    sheetUI = {
      // active: [{label, remove}], count: results showing, clear: turns every filter off
      update: function (active, count, clear) {
        onClear = clear;
        badge.hidden = !active.length;
        badge.textContent = active.length;
        opener.classList.toggle('on', active.length > 0);
        opener.setAttribute('aria-label', active.length ? 'Filter, ' + active.length + ' on' : 'Filter');
        clearAll.disabled = !active.length;
        done.textContent = 'Show ' + count + (count === 1 ? ' result' : ' results');
        activeRow.hidden = !active.length;
        activeRow.textContent = '';
        active.forEach(function (a) {
          var chip = document.createElement('button');
          chip.type = 'button';
          chip.className = 'active-chip';
          chip.setAttribute('aria-label', 'Remove filter: ' + a.label);
          chip.textContent = a.label + ' ✕';
          chip.addEventListener('click', a.remove);
          activeRow.appendChild(chip);
        });
      }
    };
  }

  // Category pages: filter the cards already on the page by category (the chips under
  // the intro, or the dropdown in the filter sheet), by type within a category (a second
  // row of chips, or the Type dropdown), by who they are for and by tags (dietary,
  // bike features). A link can open a category or type: page.html#category or #category--type.
  var list = document.getElementById('results');
  var sectionChips = list ? [] : Array.prototype.slice.call(document.querySelectorAll('.jump-chip[data-section]'));
  var typeChips = list ? [] : Array.prototype.slice.call(document.querySelectorAll('.type-chip'));
  var typeRows = Array.prototype.slice.call(document.querySelectorAll('.type-row'));
  var sectionSelect = document.getElementById('section-select');
  var typeSelect = document.getElementById('type-select');
  var pageFilters = list ? [] : Array.prototype.slice.call(document.querySelectorAll('.filter[data-gender]'));
  var tagFilters = list ? [] : Array.prototype.slice.call(document.querySelectorAll('.filter[data-tag]'));
  if (!list && sheetUI && (sectionChips.length || pageFilters.length || tagFilters.length)) {
    var grids = Array.prototype.slice.call(document.querySelectorAll('main ul.grid'));
    var chosen = [], tags = [], section = '', kind = '';
    var passes = function (li) {
      if (chosen.length && chosen.indexOf(li.dataset.g || 'unspecified') === -1) return false;
      var have = ' ' + (li.dataset.tags || '') + ' ';
      return tags.every(function (t) { return have.indexOf(' ' + t + ' ') !== -1; });
    };
    var apply = function () {
      var total = 0, typeCounts = {};
      grids.forEach(function (grid) {
        var visible = 0;
        Array.prototype.forEach.call(grid.children, function (li) {
          var ok = passes(li);
          if (ok && li.dataset.t) typeCounts[li.dataset.t] = (typeCounts[li.dataset.t] || 0) + 1;
          var show = ok && (!kind || li.dataset.t === kind);
          li.hidden = !show;
          if (show) visible++;
        });
        var heading = grid.previousElementSibling;
        var chip = heading.id && document.querySelector('.jump-chip[data-section="' + heading.id + '"]');
        if (chip) {
          var all = 0;
          Array.prototype.forEach.call(grid.children, function (li) { if (passes(li)) all++; });
          chip.querySelector('span').textContent = all;
          chip.hidden = !all && section !== heading.id;
          chip.setAttribute('aria-pressed', section === heading.id);
        }
        var inSection = !section || section === heading.id;
        grid.hidden = heading.hidden = !visible || !inSection;
        if (inSection) total += visible;
      });
      typeRows.forEach(function (row) { row.hidden = row.dataset.parent !== section; });
      typeChips.forEach(function (chip) {
        var n = typeCounts[chip.dataset.type] || 0;
        chip.querySelector('span').textContent = n;
        chip.hidden = !n && kind !== chip.dataset.type;
        chip.setAttribute('aria-pressed', kind === chip.dataset.type);
      });
      // On phones the chip rows scroll sideways: bring the chosen chips into view.
      ['.jump-chip[data-section][aria-pressed="true"]', '.type-chip[aria-pressed="true"]'].forEach(function (sel) {
        var on = document.querySelector(sel);
        if (!on || on.offsetParent === null) return;
        var row = on.parentNode, r = on.getBoundingClientRect(), rr = row.getBoundingClientRect();
        if (row.scrollWidth > row.clientWidth) row.scrollLeft += (r.left - rr.left) - (rr.width - r.width) / 2;
      });
      if (sectionSelect) { sectionSelect.value = section; sectionSelect.classList.toggle('on', !!section); }
      if (typeSelect) {
        Array.prototype.forEach.call(typeSelect.options, function (o) {
          if (o.value) o.hidden = o.disabled = o.dataset.parent !== section;
        });
        typeSelect.disabled = !section || !typeSelect.querySelector('option[data-parent="' + section + '"]');
        typeSelect.value = kind;
        typeSelect.classList.toggle('on', !!kind);
      }
      var active = [];
      if (section) {
        var on = document.querySelector('.jump-chip[data-section="' + section + '"]');
        active.push({ label: on ? on.dataset.label : section, remove: function () { setSection(''); } });
      }
      if (kind) {
        var tOn = document.querySelector('.type-chip[data-type="' + kind + '"]');
        active.push({ label: tOn ? tOn.dataset.label : kind, remove: function () { setType(''); } });
      }
      pageFilters.forEach(function (f) {
        var isOn = chosen.indexOf(f.dataset.gender) !== -1;
        f.setAttribute('aria-pressed', isOn);
        if (isOn) active.push({ label: f.dataset.label, remove: function () { f.click(); } });
      });
      tagFilters.forEach(function (f) {
        var isOn = tags.indexOf(f.dataset.tag) !== -1;
        f.setAttribute('aria-pressed', isOn);
        if (isOn) active.push({ label: f.dataset.label, remove: function () { f.click(); } });
      });
      sheetUI.update(active, total, function () { chosen = []; tags = []; section = ''; kind = ''; apply(); });
    };
    var scrollToChips = function () {
      var tools = document.querySelector('.jump');
      if (tools && tools.getBoundingClientRect().top < 0) tools.scrollIntoView({ block: 'start' });
    };
    var setSection = function (value) {
      section = value;
      kind = '';
      apply();
      if (value) scrollToChips();
    };
    var setType = function (value) {
      kind = value;
      if (value) section = value.split('--')[0];
      apply();
      if (value) scrollToChips();
    };
    sectionChips.forEach(function (chip) {
      chip.addEventListener('click', function () {
        setSection(section === chip.dataset.section ? '' : chip.dataset.section);
      });
    });
    typeChips.forEach(function (chip) {
      chip.addEventListener('click', function () { setType(kind === chip.dataset.type ? '' : chip.dataset.type); });
    });
    if (sectionSelect) sectionSelect.addEventListener('change', function () { setSection(sectionSelect.value); });
    if (typeSelect) typeSelect.addEventListener('change', function () { setType(typeSelect.value); });
    pageFilters.forEach(function (f) {
      f.querySelector('.n').textContent = document.querySelectorAll(
        'main ul.grid > li[data-g="' + (f.dataset.gender === 'unspecified' ? '' : f.dataset.gender) + '"]').length;
      f.addEventListener('click', function () {
        var i = chosen.indexOf(f.dataset.gender);
        if (i === -1) chosen.push(f.dataset.gender); else chosen.splice(i, 1);
        apply();
      });
    });
    tagFilters.forEach(function (f) {
      f.addEventListener('click', function () {
        var i = tags.indexOf(f.dataset.tag);
        if (i === -1) tags.push(f.dataset.tag); else tags.splice(i, 1);
        apply();
      });
    });
    // "Biggest saving" puts products whose retailer gives a higher earlier price first, biggest
    // difference first; "Recommended" restores the page's own order.
    var pageSort = document.getElementById('page-sort');
    if (pageSort) {
      grids.forEach(function (grid) {
        Array.prototype.forEach.call(grid.children, function (li, i) { li.dataset.pos = i; });
      });
      pageSort.addEventListener('change', function () {
        grids.forEach(function (grid) {
          var items = Array.prototype.slice.call(grid.children);
          items.sort(pageSort.value === 'saving'
            ? function (a, b) { return (+b.dataset.save || 0) - (+a.dataset.save || 0) || a.dataset.pos - b.dataset.pos; }
            : function (a, b) { return a.dataset.pos - b.dataset.pos; });
          items.forEach(function (li) { grid.appendChild(li); });
        });
        pageSort.classList.toggle('on', !!pageSort.value);
      });
    }
    // A link to a category or type (e.g. "See all" on a product page) opens with it chosen.
    var start = decodeURIComponent(location.hash.slice(1));
    if (start && document.querySelector('.type-chip[data-type="' + start + '"]')) { kind = start; section = start.split('--')[0]; }
    else if (start && document.querySelector('.jump-chip[data-section="' + start.split('--')[0] + '"]')) section = start.split('--')[0];
    apply();
  }

  // Brands page: search by name and filter by medal rating; letters with no match hide.
  var brandSearch = document.getElementById('brand-search');
  if (brandSearch) {
    var rows = Array.prototype.slice.call(document.querySelectorAll('.brand-row'));
    var groupsB = Array.prototype.slice.call(document.querySelectorAll('.brand-group'));
    var tierBtns = Array.prototype.slice.call(document.querySelectorAll('.filter[data-tier]'));
    var count = document.getElementById('brand-count'), empty = document.getElementById('brand-empty');
    var tiersOn = [];
    var norm = function (t) { return t.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[^a-z0-9 ]/g, ''); };
    rows.forEach(function (r) { r.dataset.key = norm(r.dataset.name); });
    var applyB = function () {
      var q = norm(brandSearch.value.trim()), shown = 0;
      rows.forEach(function (r) {
        var ok = (!q || r.dataset.key.indexOf(q) !== -1) && (!tiersOn.length || tiersOn.indexOf(r.dataset.tier) !== -1);
        r.hidden = !ok;
        if (ok) shown++;
      });
      groupsB.forEach(function (g) { g.hidden = !g.querySelector('.brand-row:not([hidden])'); });
      tierBtns.forEach(function (b) { b.setAttribute('aria-pressed', tiersOn.indexOf(b.dataset.tier) !== -1); });
      count.textContent = (q || tiersOn.length) ? shown + ' of ' + rows.length + ' brands' : rows.length + ' brands';
      empty.hidden = shown > 0;
    };
    brandSearch.addEventListener('input', applyB);
    tierBtns.forEach(function (b) {
      b.addEventListener('click', function () {
        var i = tiersOn.indexOf(b.dataset.tier);
        if (i === -1) tiersOn.push(b.dataset.tier); else tiersOn.splice(i, 1);
        applyB();
      });
    });
    applyB();
  }

  // Feedback form (contact.html#feedback): sends to the BuyBritish database, which only lets
  // visitors add feedback. Links can preset the topic: contact.html?type=rating&about=...#feedback
  var fbForm = document.getElementById('feedback-form');
  if (fbForm) {
    var FB_URL = 'https://emnnkcmpyrlfiszhwjsw.supabase.co/rest/v1/feedback';
    var FB_KEY = 'sb_publishable_EXFik5Db02VRpCshGHCJLg_7_Fou_-g';
    var params = new URLSearchParams(location.search);
    var kindSel = document.getElementById('fb-kind'), msg = document.getElementById('fb-message');
    var email = document.getElementById('fb-email'), status = document.getElementById('fb-status');
    var send = document.getElementById('fb-send'), about = (params.get('about') || '').slice(0, 300);
    if (['brand', 'rating', 'site', 'other'].indexOf(params.get('type')) !== -1) kindSel.value = params.get('type');
    if (about) {
      document.getElementById('fb-about').textContent = about;
      document.getElementById('fb-about-row').hidden = false;
    }
    var hints = { brand: 'Which brand or product? Where is it made, if you know?',
                  rating: 'What looks wrong? A link to where the brand says otherwise helps us check.',
                  site: 'What could be better, or what went wrong?', other: '' };
    var hint = function () { msg.placeholder = hints[kindSel.value] || ''; };
    kindSel.addEventListener('change', hint);
    hint();
    var say = function (text, ok) { status.textContent = text; status.className = 'fb-status ' + (ok ? 'ok' : 'err'); };
    fbForm.addEventListener('submit', function (e) {
      e.preventDefault();
      var text = msg.value.trim(), mail = email.value.trim();
      if (text.length < 3) { say('Please write a little more.', false); msg.focus(); return; }
      if (mail && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(mail)) { say('That email address doesn\'t look right.', false); email.focus(); return; }
      if (document.getElementById('fb-website').value) { say('Thank you, your feedback has been sent.', true); fbForm.reset(); return; }
      send.disabled = true;
      say('Sending…', true);
      fetch(FB_URL, {
        method: 'POST',
        headers: { apikey: FB_KEY, 'Content-Type': 'application/json', Prefer: 'return=minimal' },
        body: JSON.stringify({ kind: kindSel.value, message: text, email: mail || null,
                               page: (document.referrer || '').replace(/^https?:\/\/[^/]+/, '').slice(0, 300) || null,
                               about: about || null })
      }).then(function (r) {
        if (!r.ok) throw new Error(r.status);
        say('Thank you, your feedback has been sent.', true);
        msg.value = '';
      }).catch(function () {
        say('Sorry, that didn\'t send. Please try again, or email hello@buybritish.co.', false);
      }).then(function () { send.disabled = false; });
    });
  }

  // Search page.
  if (!list) return;
  var form = document.getElementById('search-form'), input = form.querySelector('input');
  var sortEl = document.getElementById('sort'), countEl = document.getElementById('count');
  var kicker = document.getElementById('kicker'), empty = document.getElementById('empty');
  var more = document.getElementById('more'), tries = document.getElementById('tries');
  var filters = document.querySelectorAll('.filter');
  var ORDER = { gold: 0, silver: 1, bronze: 2 }, NAMES = { gold: 'Gold', silver: 'Silver', bronze: 'Bronze' };
  var GENDERS = ['women', 'men', 'kids', 'unisex', 'unspecified'];
  var PAGE = 48, products = [], shown = PAGE;
  var params = new URLSearchParams(location.search);
  var state = {
    q: params.get('q') || '',
    tiers: (params.get('tier') || '').split(',').filter(function (t) { return t in ORDER; }),
    direct: params.get('direct') === '1',
    sale: params.get('sale') === '1',
    shop: params.get('shop') || '',
    genders: (params.get('for') || '').split(',').filter(function (x) { return GENDERS.indexOf(x) !== -1; }),
    sort: params.get('sort') || 'most_british'
  };
  input.value = state.q;
  input.dispatchEvent(new Event('input'));
  sortEl.value = state.sort;
  if (!sortEl.value) { sortEl.value = state.sort = 'most_british'; }

  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function money(p) { return '£' + p.toLocaleString('en-GB', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }
  function card(p) { return window.bbCard(p, ''); }
  function syncUrl() {
    var u = new URLSearchParams();
    if (state.q) u.set('q', state.q);
    if (state.tiers.length) u.set('tier', state.tiers.join(','));
    if (state.direct) u.set('direct', '1');
    if (state.sale) u.set('sale', '1');
    if (state.shop) u.set('shop', state.shop);
    if (state.genders.length) u.set('for', state.genders.join(','));
    if (state.sort !== 'most_british') u.set('sort', state.sort);
    var qs = u.toString();
    history.replaceState(null, '', qs ? '?' + qs : location.pathname);
  }
  function render() {
    var words = state.q.toLowerCase().split(/\s+/).filter(Boolean);
    var matched = products.filter(function (p) {
      return words.every(function (w) { return p.k.indexOf(w) !== -1; });
    });
    function inName(p) { var t = p.t.toLowerCase(); return words.every(function (w) { return t.indexOf(w) !== -1; }) ? 1 : 0; }
    var counts = { gold: 0, silver: 0, bronze: 0 };
    var forCounts = { women: 0, men: 0, kids: 0, unisex: 0, unspecified: 0 };
    var saleCount = 0;
    matched.forEach(function (p) { counts[p.m]++; forCounts[p.g || 'unspecified']++; if (p.w) saleCount++; });
    var out = matched.filter(function (p) {
      return (!state.tiers.length || state.tiers.indexOf(p.m) !== -1) && (!state.direct || p.d) && (!state.sale || p.w) && (!state.shop || p.r === state.shop) &&
        (!state.genders.length || state.genders.indexOf(p.g || 'unspecified') !== -1);
    });
    var by = {
      // Products whose own name matches come before ones matched only by brand or category.
      most_british: function (a, b) { return inName(b) - inName(a) || ORDER[a.m] - ORDER[b.m] || a.p - b.p; },
      price_asc: function (a, b) { return a.p - b.p; },
      price_desc: function (a, b) { return b.p - a.p; },
      // Biggest saving between the retailer's was-price and today's price; products not on sale last.
      saving: function (a, b) { return (b.sv || 0) - (a.sv || 0) || ORDER[a.m] - ORDER[b.m] || a.p - b.p; },
      name_asc: function (a, b) { return a.t.localeCompare(b.t); },
      name_desc: function (a, b) { return b.t.localeCompare(a.t); }
    };
    out.sort(by[state.sort] || by.most_british);
    var active = [];
    filters.forEach(function (f) {
      var on = f.dataset.tier ? state.tiers.indexOf(f.dataset.tier) !== -1
        : f.dataset.gender ? state.genders.indexOf(f.dataset.gender) !== -1
        : f.dataset.sale ? state.sale : state.direct;
      f.setAttribute('aria-pressed', on);
      if (on) active.push({ label: f.dataset.label, remove: function () { f.click(); } });
      var n = f.querySelector('.n');
      if (n) n.textContent = f.dataset.tier ? counts[f.dataset.tier] : f.dataset.sale ? saleCount : forCounts[f.dataset.gender];
    });
    if (state.shop) active.push({ label: state.shop, remove: function () { state.shop = ''; change(); } });
    kicker.textContent = state.q ? 'Results for "' + state.q + '"' : state.shop ? (state.sale ? 'Sale items at ' : 'Products at ') + state.shop : 'All British finds';
    countEl.textContent = out.length + (out.length === 1 ? ' result' : ' results');
    tries.hidden = !!state.q;
    list.innerHTML = out.slice(0, shown).map(card).join('');
    if (window.bbSaved) window.bbSaved.mark(list);
    empty.hidden = out.length > 0;
    more.hidden = out.length <= shown;
    sheetUI.update(active, out.length, function () {
      state.tiers = []; state.genders = []; state.direct = false; state.sale = false; state.shop = ''; change();
    });
    syncUrl();
  }
  function change() { shown = PAGE; render(); }

  input.addEventListener('input', function () { state.q = input.value.trim(); change(); });
  form.addEventListener('submit', function (e) { e.preventDefault(); input.blur(); });
  sortEl.addEventListener('change', function () { state.sort = sortEl.value; change(); });
  filters.forEach(function (f) {
    f.addEventListener('click', function () {
      var set = f.dataset.tier ? state.tiers : f.dataset.gender ? state.genders : null;
      var value = f.dataset.tier || f.dataset.gender;
      if (set) {
        var i = set.indexOf(value);
        if (i === -1) set.push(value); else set.splice(i, 1);
      } else if (f.dataset.sale) { state.sale = !state.sale; } else { state.direct = !state.direct; }
      change();
    });
  });
  document.querySelectorAll('.try').forEach(function (b) {
    b.addEventListener('click', function () { input.value = b.textContent; input.dispatchEvent(new Event('input')); });
  });
  document.getElementById('reset').addEventListener('click', function () {
    state.tiers = []; state.genders = []; state.direct = false; state.sale = false; state.shop = ''; input.value = ''; input.dispatchEvent(new Event('input'));
  });
  more.addEventListener('click', function () { shown += PAGE; render(); });

  fetch('products.json').then(function (r) { return r.json(); }).then(function (data) {
    products = data; render();
  }).catch(function () { countEl.textContent = 'Search could not load. Please refresh the page.'; });
})();

// "Ends today" / "Ends in 3 days", worked out from today's UK date so a cached page stays right.
(function () {
  var ends = document.querySelectorAll('.ends[data-ends]');
  if (!ends.length) return;
  var ukToday;
  try { ukToday = new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/London' }).format(new Date()); }
  catch (e) { ukToday = new Date().toISOString().slice(0, 10); }
  var t0 = Date.parse(ukToday + 'T00:00:00Z'), MONTHS = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ');
  ends.forEach(function (el) {
    var d = Date.parse(el.dataset.ends + 'T00:00:00Z'), days = Math.round((d - t0) / 864e5);
    if (days < 0) { var item = el.closest('.promo'); if (item) item.dataset.expired = '1'; el.textContent = 'Ended'; return; }
    el.textContent = days === 0 ? 'Ends today' : days === 1 ? 'Ends tomorrow' : days <= 14 ? 'Ends in ' + days + ' days'
      : 'Ends ' + new Date(d).getUTCDate() + ' ' + MONTHS[new Date(d).getUTCMonth()];
    if (days <= 3) el.classList.add('soon');
  });
})();

// Deals page: category, medal rating and size-of-discount filters; sort by biggest saving or ending soonest.
(function () {
  var list = document.getElementById('deal-list');
  if (!list) return;
  var SHOW = 4;
  var catEl = document.getElementById('deal-cat'), sortEl = document.getElementById('deal-sort');
  var totalEl = document.getElementById('deal-total'), emptyEl = document.getElementById('deal-empty');
  var tierBtns = document.querySelectorAll('.deal-tools .filter[data-tier]');
  var minBtns = document.querySelectorAll('.deal-tools .filter[data-min]');
  var shops = Array.prototype.slice.call(list.querySelectorAll('.deal-shop'));
  var params = new URLSearchParams(location.search);
  var state = { cat: params.get('cat') || '', tiers: (params.get('tier') || '').split(',').filter(Boolean),
                min: +params.get('min') || 0, sort: params.get('sort') === 'ending' ? 'ending' : 'saving' };
  if (catEl) catEl.value = state.cat;
  if (catEl && catEl.value !== state.cat) state.cat = '';
  sortEl.value = state.sort;

  function render() {
    var nShops = 0, nDeals = 0;
    shops.forEach(function (shop) {
      var best = 0, shown = 0, anyCard = false;
      shop.querySelectorAll('.deal-grid > li').forEach(function (li) {
        var ok = (!state.cat || li.dataset.p === state.cat) && (!state.tiers.length || state.tiers.indexOf(li.dataset.m) !== -1) &&
          (+li.dataset.save || 0) >= state.min;
        if (ok) { anyCard = true; nDeals++; best = Math.max(best, +li.dataset.save || 0); }
        li.hidden = !ok || shown >= SHOW;
        if (ok) shown++;
      });
      var anyPromo = false, soonest = '';
      shop.querySelectorAll('.promo').forEach(function (pr) {
        // A promotion has no category of its own: with a category chosen it shows only if the shop
        // has reduced products there. With a minimum discount it needs a stated percentage that big.
        var ok = !pr.dataset.expired && (!state.tiers.length || state.tiers.indexOf(pr.dataset.m) !== -1) &&
          (!state.min || (+pr.dataset.pct || 0) >= state.min) && (!state.cat || anyCard);
        pr.hidden = !ok;
        if (ok) { anyPromo = true; nDeals++; best = Math.max(best, +pr.dataset.pct || 0);
          if (pr.dataset.ends && (!soonest || pr.dataset.ends < soonest)) soonest = pr.dataset.ends; }
      });
      shop.hidden = !(anyCard || anyPromo);
      shop.dataset.liveBest = best;
      shop.dataset.liveEnds = soonest || '9999-12-31';
      if (!shop.hidden) nShops++;
    });
    var order = shops.slice().sort(state.sort === 'ending'
      ? function (a, b) { return a.dataset.liveEnds < b.dataset.liveEnds ? -1 : a.dataset.liveEnds > b.dataset.liveEnds ? 1 : b.dataset.liveBest - a.dataset.liveBest; }
      : function (a, b) { return b.dataset.liveBest - a.dataset.liveBest; });
    order.forEach(function (shop) { list.appendChild(shop); });
    tierBtns.forEach(function (b) { b.setAttribute('aria-pressed', state.tiers.indexOf(b.dataset.tier) !== -1); });
    minBtns.forEach(function (b) { b.setAttribute('aria-pressed', +b.dataset.min === state.min); });
    if (catEl) catEl.classList.toggle('on', !!state.cat);
    totalEl.textContent = nShops + (nShops === 1 ? ' shop · ' : ' shops · ') + nDeals + (nDeals === 1 ? ' deal' : ' deals');
    emptyEl.hidden = nShops > 0;
    var u = new URLSearchParams();
    if (state.cat) u.set('cat', state.cat);
    if (state.tiers.length) u.set('tier', state.tiers.join(','));
    if (state.min) u.set('min', state.min);
    if (state.sort !== 'saving') u.set('sort', state.sort);
    var qs = u.toString();
    history.replaceState(null, '', (qs ? '?' + qs : location.pathname) + location.hash);
  }
  if (catEl) catEl.addEventListener('change', function () { state.cat = catEl.value; render(); });
  sortEl.addEventListener('change', function () { state.sort = sortEl.value; render(); });
  tierBtns.forEach(function (b) { b.addEventListener('click', function () {
    var i = state.tiers.indexOf(b.dataset.tier);
    if (i === -1) state.tiers.push(b.dataset.tier); else state.tiers.splice(i, 1);
    render();
  }); });
  minBtns.forEach(function (b) { b.addEventListener('click', function () {
    state.min = state.min === +b.dataset.min ? 0 : +b.dataset.min; render();
  }); });
  render();
})();

// ---------------------------------------------------------------- shared tile builder
(function () {
  var NAMES = { gold: 'Gold', silver: 'Silver', bronze: 'Bronze' };
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function money(p) { return '£' + (+p).toLocaleString('en-GB', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }
  function slug(s) { return String(s || '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, ''); }
  window.bbEsc = esc; window.bbMoney = money; window.bbSlug = slug; window.bbTierName = NAMES;
  window.bbMedal = function (m, size) {
    size = size || 20;
    return '<svg class="medal" width="' + size + '" height="' + Math.round(size * 1.15) + '" role="img" aria-label="' + NAMES[m] +
      ' medal rating"><use href="#medal-' + m + '"/></svg>';
  };
  // p uses the products.json fields: s slug, t title, b brand, r shop, o origin, m medal, d direct, p price,
  // v varies, w was-price, i image, id product key, pg page, sc section.
  window.bbCard = function (p, root, extra) {
    root = root || '';
    return '<li class="card' + (extra || '') + '" data-id="' + esc(p.id) + '" data-pr="' + p.p + '"' + (p.w ? ' data-w="' + p.w + '"' : '') +
      ' data-g="' + esc(p.g || '') + '" data-m="' + p.m + '" data-p="' + esc(p.pg || '') + '" data-sc="' + esc(p.sc || '') + '">' +
      '<a href="' + root + esc(p.u || ('p/' + p.s + '.html')) + '">' +
      '<div class="thumb"><img src="' + esc(p.i) + '" alt="' + esc(p.t) + '" loading="lazy" width="480" height="600">' +
      '<span class="chips"><span class="chip chip-' + p.m + '">' + window.bbMedal(p.m) + NAMES[p.m] + '</span>' +
      (p.d ? '<span class="chip chip-direct">Direct</span>' : '') + '</span></div>' +
      '<div class="card-body"><span class="brand">' + esc(p.b) + '</span><span class="name">' + esc(p.t) + '</span>' +
      '<span class="price">' + (p.v ? 'From ' : '') + money(p.p) + (p.w ? ' <s class="was">' + money(p.w) + '</s> <span class="sale-tag">Sale</span>' : '') +
      '</span>' + (p.o ? '<span class="origin">' + esc(p.o) + '</span>' : '') +
      '<span class="strip"><span>' + esc(p.r || p.b) + '</span><b>View ›</b></span></div></a>' +
      '<button type="button" class="fav" aria-pressed="false" aria-label="Save ' + esc(p.t) + '"><svg width="20" height="20" aria-hidden="true"><use href="#heart"/></svg></button></li>';
  };
})();

// ---------------------------------------------------------------- saved products and followed brands
// Stored on this device only, in localStorage under one versioned key. Shape (ready to sync to an
// account later: every change carries a time, and removals are kept as tombstones):
//   { v: 1,
//     items:   { "product:<key>": { at: ISO time saved, snap: {t,b,r,m,p,w,v,i,u,pg,sc} },
//                "brand:<slug>" | "shop:<slug>": { at, snap: {n, m, u} } },
//     removed: { "<same keys>": ISO time removed },
//     lastVisit, prevVisit: ISO times of My Shop visits (for "New from your brands") }
// Product keys come from build_site.product_key (merchant + feed brand + product name, hashed), so
// they survive the daily rebuild. If storage is blocked, everything still works for the page.
(function () {
  var KEY = 'buybritish.saved.v1', data = null, blocked = false;
  function fresh() { return { v: 1, items: {}, removed: {} }; }
  function load() {
    if (data) return data;
    try { data = JSON.parse(window.localStorage.getItem(KEY) || 'null'); } catch (e) { blocked = true; data = null; }
    if (!data || data.v !== 1 || typeof data.items !== 'object') data = fresh();
    if (!data.removed) data.removed = {};
    return data;
  }
  function save() {
    var cutoff = Date.now() - 180 * 864e5;  // tombstones are only needed until a sync; keep six months
    Object.keys(data.removed).forEach(function (k) { if (Date.parse(data.removed[k]) < cutoff) delete data.removed[k]; });
    try { window.localStorage.setItem(KEY, JSON.stringify(data)); } catch (e) { blocked = true; }
  }
  function has(k) { return !!load().items[k]; }
  function set(k, on, snap) {
    var d = load(), now = new Date().toISOString();
    if (on) { d.items[k] = { at: now, snap: snap || {} }; delete d.removed[k]; }
    else if (d.items[k]) { delete d.items[k]; d.removed[k] = now; }
    save(); refresh();
  }
  function tileSnap(li) {
    var q = function (sel) { var el = li.querySelector(sel); return el ? el.textContent.trim() : ''; };
    var img = li.querySelector('img'), a = li.querySelector('a');
    var href = a ? a.getAttribute('href').replace(/^(\.\.\/)+/, '') : '';
    return { t: q('.name'), b: q('.brand'), r: q('.strip span'), m: li.dataset.m, p: +li.dataset.pr || 0, w: +li.dataset.w || 0,
             v: /^From /.test(q('.price')) ? 1 : 0, i: img ? img.getAttribute('src') : '', u: href, pg: li.dataset.p || '', sc: li.dataset.sc || '' };
  }
  function mark(root) {
    (root || document).querySelectorAll('.card[data-id] > .fav').forEach(function (b) {
      b.setAttribute('aria-pressed', has('product:' + b.parentNode.dataset.id));
    });
    (root || document).querySelectorAll('.save-row[data-id] .fav').forEach(function (b) {
      var on = has('product:' + b.closest('.save-row').dataset.id);
      b.setAttribute('aria-pressed', on);
      var t = b.querySelector('.fav-text'); if (t) t.textContent = on ? 'Saved' : 'Save';
    });
    (root || document).querySelectorAll('.follow[data-follow]').forEach(function (b) {
      var on = has(b.dataset.follow);
      b.setAttribute('aria-pressed', on);
      b.textContent = (on ? 'Following' : 'Follow') + (b.dataset.label ? ' ' + b.dataset.label : '');
    });
  }
  function count() { return Object.keys(load().items).length; }
  function refresh() {
    mark();
    var n = count();
    document.querySelectorAll('.nav-count').forEach(function (el) { el.textContent = n; el.hidden = !n; });
    document.querySelectorAll('.nav-myshop').forEach(function (a) {
      a.setAttribute('aria-label', 'My Shop' + (n ? ', ' + n + ' saved' : ''));
    });
    if (window.bbMyShop) window.bbMyShop();
  }
  document.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('.fav, .follow');
    if (!b) return;
    e.preventDefault();
    if (b.classList.contains('follow')) {
      set(b.dataset.follow, !has(b.dataset.follow), { n: b.dataset.name, m: b.dataset.m, u: b.dataset.u });
      return;
    }
    var row = b.closest('.save-row'), li = b.closest('.card[data-id]');
    if (row) {
      var snap = {}; try { snap = JSON.parse(row.dataset.snap); } catch (err) {}
      set('product:' + row.dataset.id, !has('product:' + row.dataset.id), snap);
    } else if (li) {
      set('product:' + li.dataset.id, !has('product:' + li.dataset.id), tileSnap(li));
    }
  });
  window.addEventListener('storage', function (e) { if (e.key === KEY) { data = null; refresh(); } });
  window.bbSaved = { load: load, save: save, has: has, set: set, mark: mark, count: count, blocked: function () { load(); return blocked; } };
  refresh();
})();

// ---------------------------------------------------------------- My Shop
(function () {
  var full = document.getElementById('ms-full');
  if (!full) return;
  var S = window.bbSaved, esc = window.bbEsc, slug = window.bbSlug;
  var products = null, byId = {}, brands = {}, promos = [], ready = false;
  var SHOW = 8, shownSale = SHOW, shownNew = SHOW;
  var d = S.load(), now = Date.now();
  // A visit starts when My Shop is opened more than an hour after the last time.
  if (!d.lastVisit || now - Date.parse(d.lastVisit) > 36e5) { d.prevVisit = d.lastVisit || null; }
  d.lastVisit = new Date(now).toISOString();
  S.save();
  if (S.blocked()) document.getElementById('ms-blocked').hidden = false;
  var sortEl = document.getElementById('ms-sort'), shopEl = document.getElementById('ms-shop');

  function getJSON(u) { return fetch(u).then(function (r) { if (!r.ok) throw new Error(u); return r.json(); }); }
  Promise.all([getJSON('products.json'), getJSON('brands.json'), getJSON('promotions.json').catch(function () { return []; })])
    .then(function (res) {
      products = res[0];
      products.forEach(function (p) { if (!byId[p.id]) byId[p.id] = p; });
      products = Object.keys(byId).map(function (k) { return byId[k]; });
      res[1].forEach(function (b) { brands[b.k] = b; });
      promos = res[2];
      ready = true; render();
    })
    .catch(function () { document.getElementById('ms-loading').textContent = 'My Shop could not load. Please refresh the page.'; });

  function followKeysOf(p) { return ['brand:' + slug(p.b), 'shop:' + slug(p.r)]; }
  function ukDay(iso) {
    try { return new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/London' }).format(new Date(iso)); }
    catch (e) { return iso.slice(0, 10); }
  }
  function endsText(e) {
    if (!e) return 'No end date given';
    var t0 = Date.parse(ukDay(new Date().toISOString()) + 'T00:00:00Z'), days = Math.round((Date.parse(e + 'T00:00:00Z') - t0) / 864e5);
    if (days < 0) return '';
    return days === 0 ? 'Ends today' : days === 1 ? 'Ends tomorrow' : days <= 14 ? 'Ends in ' + days + ' days'
      : 'Ends ' + new Date(e + 'T00:00:00Z').toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' });
  }
  function promoCard(p) {
    var ends = endsText(p.e);
    if (p.e && !ends) return '';
    return '<li class="promo"><p class="promo-shop">' + esc(p.r) + '</p><p class="promo-title">' + esc(p.t) + '</p>' +
      (p.d && p.d.toLowerCase().indexOf(p.t.toLowerCase()) !== 0 ? '<p class="promo-desc">' + esc(p.d) + '</p>' : '') +
      '<p class="promo-meta"><span class="ends' + (/today|tomorrow|in [1-3] days/.test(ends) ? ' soon' : '') + '">' + esc(ends) + '</span></p>' +
      (p.x ? '<p class="promo-note">Offer from ' + esc(p.r) + ', which also sells brands without a medal rating. Look for the medal rating on each product.</p>' : '') +
      (p.u ? '<a class="btn btn-navy promo-btn" href="' + esc(p.u) + '" rel="sponsored noopener" target="_blank">See the offer at ' + esc(p.r) + '</a>' : '') + '</li>';
  }
  function merchantTile(k, b, snap, follow) {
    b = b || { n: snap.n, m: snap.m || 'silver', c: 0, s: 0, u: snap.u || '' };
    var gone = !brands[k];
    return '<li class="ms-merchant' + (gone ? ' is-gone' : '') + '"><a href="' + esc(b.u) + '">' +
      (b.l ? '<img src="logos/' + esc(k.split(':')[1]) + '.webp" alt="" width="56" height="56" loading="lazy">' : '<span class="ms-mono">' + esc((b.n || '?').charAt(0)) + '</span>') +
      '<span class="ms-mname">' + esc(b.n) + '</span>' +
      '<span class="chip chip-' + b.m + '">' + window.bbMedal(b.m, 18) + window.bbTierName[b.m] + '</span>' +
      '<span class="ms-mcount">' + (gone ? 'No products listed right now' : b.c + ' product' + (b.c === 1 ? '' : 's') + (b.shop ? ' · shop' : '')) + '</span>' +
      (b.s ? '<span class="sale-tag">On sale</span>' : '') + '</a>' +
      '<button type="button" class="follow follow-sm" data-follow="' + esc(k) + '" data-name="' + esc(b.n) + '" data-m="' + esc(b.m) + '" data-u="' + esc(b.u) + '" aria-pressed="' + (follow ? 'true' : 'false') + '">' + (follow ? 'Following' : 'Follow') + '</button></li>';
  }
  function similar(snap) {
    var pool = products.filter(function (p) { return p.pg === snap.pg && p.sc === snap.sc; });
    if (pool.length < 4) pool = pool.concat(products.filter(function (p) { return p.pg === snap.pg && p.sc !== snap.sc; }));
    var rank = { gold: 0, silver: 1, bronze: 2 };
    return pool.sort(function (a, b) { return rank[a.m] - rank[b.m] || Math.abs(a.p - snap.p) - Math.abs(b.p - snap.p); }).slice(0, 4);
  }

  window.bbMyShop = function () { if (ready) render(); };
  function render() {
    document.getElementById('ms-loading').hidden = true;
    var items = S.load().items, keys = Object.keys(items);
    var savedKeys = keys.filter(function (k) { return k.indexOf('product:') === 0; });
    var followKeys = keys.filter(function (k) { return k.indexOf('brand:') === 0 || k.indexOf('shop:') === 0; });
    var empty = !keys.length;
    document.getElementById('ms-empty').hidden = !empty;
    full.hidden = empty;
    if (empty) {
      var list = Object.keys(brands).map(function (k) { return brands[k]; }).filter(function (b) { return !b.shop; });
      var pick = [];
      ['gold', 'silver'].forEach(function (t) {
        pick = pick.concat(list.filter(function (b) { return b.m === t; }).sort(function (a, b) { return b.c - a.c; }).slice(0, t === 'gold' ? 4 : 2));
      });
      document.getElementById('ms-suggest').innerHTML = pick.map(function (b) { return merchantTile(b.k, b, null, false); }).join('');
      return;
    }
    var follows = {}; followKeys.forEach(function (k) { follows[k] = 1; });
    var isFollowed = function (p) { return followKeysOf(p).some(function (k) { return follows[k]; }); };

    // On sale now: saved products with a was-price today, then followed brands' reduced products.
    var saleSeen = {}, sale = [];
    savedKeys.forEach(function (k) { var p = byId[k.slice(8)]; if (p && p.w) { sale.push(p); saleSeen[p.id] = 1; } });
    products.filter(function (p) { return p.w && !saleSeen[p.id] && isFollowed(p); })
      .sort(function (a, b) { return (b.sv || 0) - (a.sv || 0); }).forEach(function (p) { sale.push(p); });
    var myPromos = promos.filter(function (p) { return p.k.some(function (k) { return follows[k]; }); }).map(promoCard).join('');
    document.getElementById('ms-promos').innerHTML = myPromos;
    document.getElementById('ms-promos').hidden = !myPromos;
    document.getElementById('ms-promo-note').hidden = !myPromos;
    document.getElementById('ms-sale-grid').innerHTML = sale.slice(0, shownSale).map(function (p) { return window.bbCard(p, ''); }).join('');
    document.getElementById('ms-sale-more').hidden = sale.length <= shownSale;
    document.getElementById('ms-sale').hidden = !sale.length && !myPromos;

    // New from your brands: first listed after the previous visit.
    var prev = S.load().prevVisit, fresh = [];
    if (prev && followKeys.length) {
      var since = ukDay(prev);
      fresh = products.filter(function (p) { return p.f && p.f > since && isFollowed(p); })
        .sort(function (a, b) { return a.f < b.f ? 1 : a.f > b.f ? -1 : 0; });
      document.getElementById('ms-new-since').textContent = 'Since your last visit on ' +
        new Date(prev).toLocaleDateString('en-GB', { day: 'numeric', month: 'long' });
    }
    document.getElementById('ms-new-grid').innerHTML = fresh.slice(0, shownNew).map(function (p) { return window.bbCard(p, ''); }).join('');
    document.getElementById('ms-new-more').hidden = fresh.length <= shownNew;
    document.getElementById('ms-new').hidden = !fresh.length;

    // Your saved products: today's details where the product is still listed, the snapshot where not.
    var live = [], gone = [];
    savedKeys.forEach(function (k) {
      var id = k.slice(8), it = items[k], p = byId[id];
      if (p) live.push({ p: p, at: it.at }); else gone.push({ id: id, s: it.snap || {}, at: it.at });
    });
    var shops = {}; live.forEach(function (x) { shops[x.p.r] = 1; }); gone.forEach(function (x) { if (x.s.r) shops[x.s.r] = 1; });
    var cur = shopEl.value;
    shopEl.innerHTML = '<option value="">All merchants</option>' + Object.keys(shops).sort().map(function (r) {
      return '<option value="' + esc(r) + '"' + (r === cur ? ' selected' : '') + '>' + esc(r) + '</option>'; }).join('');
    if (cur && !shops[cur]) shopEl.value = '';
    var f = shopEl.value;
    var by = {
      recent: function (a, b) { return a.at < b.at ? 1 : -1; },
      price_asc: function (a, b) { return a.p.p - b.p.p; },
      price_desc: function (a, b) { return b.p.p - a.p.p; },
      saving: function (a, b) { return (b.p.sv || 0) - (a.p.sv || 0) || (a.at < b.at ? 1 : -1); }
    };
    var shown = live.filter(function (x) { return !f || x.p.r === f; }).sort(by[sortEl.value] || by.recent);
    document.getElementById('ms-saved-grid').innerHTML = shown.map(function (x) { return window.bbCard(x.p, ''); }).join('');
    document.getElementById('ms-gone').innerHTML = gone.filter(function (x) { return !f || x.s.r === f; }).map(function (x) {
      var sim = similar(x.s);
      return '<div class="ms-gone-item"><div class="ms-gone-card">' +
        (x.s.i ? '<img src="' + esc(x.s.i) + '" alt="" width="96" height="120" loading="lazy">' : '') +
        '<div><p class="brand">' + esc(x.s.b || '') + '</p><p class="ms-gone-name">' + esc(x.s.t || 'Saved product') + '</p>' +
        '<p class="ms-gone-status">No longer available' + (x.s.r ? ' at ' + esc(x.s.r) : '') + '</p>' +
        '<button type="button" class="text-link ms-remove" data-remove="product:' + esc(x.id) + '">Remove</button></div></div>' +
        (sim.length ? '<p class="kicker">Similar British products</p><ul class="grid ms-similar">' + sim.map(function (p) { return window.bbCard(p, ''); }).join('') + '</ul>' : '') +
        '</div>';
    }).join('');
    document.getElementById('ms-saved-count').textContent = savedKeys.length + ' saved';
    document.getElementById('ms-saved').hidden = !savedKeys.length;

    // Your merchants
    document.getElementById('ms-merchants').innerHTML = followKeys.sort(function (a, b) { return items[a].at < items[b].at ? 1 : -1; })
      .map(function (k) { return merchantTile(k, brands[k], items[k].snap || {}, true); }).join('');
    document.getElementById('ms-follows').hidden = !followKeys.length;
    S.mark(full);
  }
  sortEl.addEventListener('change', render);
  shopEl.addEventListener('change', render);
  document.getElementById('ms-sale-more').addEventListener('click', function () { shownSale += 24; render(); });
  document.getElementById('ms-new-more').addEventListener('click', function () { shownNew += 24; render(); });
  document.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('[data-remove]');
    if (b) { S.set(b.dataset.remove, false); }
  });
})();

