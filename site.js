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
  function card(p) {
    return '<li class="card" data-g="' + p.g + '"><a href="p/' + p.s + '.html">' +
      '<div class="thumb"><img src="' + esc(p.i) + '" alt="' + esc(p.t) + '" loading="lazy" width="480" height="600">' +
      '<span class="chips"><span class="chip chip-' + p.m + '"><svg class="medal" width="20" height="23" role="img" aria-label="' +
      NAMES[p.m] + ' medal rating"><use href="#medal-' + p.m + '"/></svg>' + NAMES[p.m] + '</span>' +
      (p.d ? '<span class="chip chip-direct">Direct</span>' : '') + '</span></div>' +
      '<div class="card-body"><span class="brand">' + esc(p.b) + '</span><span class="name">' + esc(p.t) + '</span>' +
      '<span class="price">' + (p.v ? 'From ' : '') + money(p.p) + (p.w ? ' <s class="was">' + money(p.w) + '</s> <span class="sale-tag">Sale</span>' : '') + '</span><span class="origin">' + esc(p.o) + '</span>' +
      '<span class="strip"><span>' + esc(p.r || p.b) + '</span><b>View ›</b></span></div></a></li>';
  }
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
