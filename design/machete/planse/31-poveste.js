// Planșele 31-poveste-*: cele nouă cadre ale poveștii „Festivalul tău” (#185), construite dintr-un singur loc,
// ca un cadru să arate la fel pe toate planșele și pe toate mărimile de telefon.
// Cifrele sunt cele din aplicație: vizitele din `SampleFestivalService.swift`, programul din
// `Resources/beach-please-2025.json`, zonele din `map/demo-map.geojson`, calculate ca în `FestivalRecap.swift`.

const sym = (name, cls = '') => `<i class="sf ${cls}" style="--s:url(../kit/symbols/${name}.png)"></i>`;

const STATUS = `<div class="island"></div><div class="status"><span class="ora">9:41</span><span class="dreapta">${sym('cellularbars')}${sym('wifi')}${sym('battery.100percent', 'bat')}</span></div>`;

const DATA = {
  event: 'Beach, Please! 2025',
  // Seri: timpul în Nibiru (minute), sosirea și plecarea, ca poziții pe axa 18:00–06:00 (720 de minute).
  nights: [
    { day: 'joi 10', time: '6 h 12 min', minutes: 372, from: 166, to: 538 },
    { day: 'vin 11', time: '6 h 33 min', minutes: 393, from: 178, to: 571 },
    { day: 'sâm 12', time: '10 h 53 min', minutes: 653, from: 44, to: 697 },
    { day: 'dum 13', time: '6 h 53 min', minutes: 413, from: 141, to: 554 },
  ],
  artists: [
    ['Yeat', '1 h 48 min'], ['A$AP Rocky', '1 h 30 min'], ['Rick Ross', '1 h 24 min'], ['Young Thug', '1 h 21 min'],
    ['21 Savage', '1 h 16 min'], ['Lil Baby', '1 h 13 min'], ['NAV', '1 h 11 min'],
  ],
  // Favoriții demo, în ordinea preferinței; Puya a început după plecare.
  favourites: [['A$AP Rocky', 1], ['Yeat', 1], ['Ken Carson', 1], ['21 Savage', 1], ['INNA', 1], ['Puya', 0]],
  // Zonele, de la cea mai lungă ședere; restul se adună într-un bloc. Suma: 1831 de minute = 30 h 31 min.
  zones: [
    { name: 'Nibiru<br>Arena', time: '20 h 8 min', minutes: 1208, pal: 'roz', big: true },
    { name: 'Promenadă și alei', time: '4 h 47 min', minutes: 287, pal: 'albastru' },
    { name: 'Food Corner', time: '1 h 38 min', minutes: 98, pal: 'lila' },
    { name: 'Alte 5 locuri', time: '3 h 58 min', minutes: 238, pal: 'hartie' },
  ],
};

const posterCard = (extra = '') => `
  <div class="poster pal-indigo ${extra}">
    <div class="ph"><span class="p p-line">${DATA.event}</span><span class="sim on-color">Date simulate</span></div>
    <div class="rule top"></div>
    <span class="p p-hero accent">Mereu<br>la scenă</span>
    <div class="sp"></div>
    <div class="pa">${DATA.artists.slice(0, 4).map(([n]) => `<span class="p p-title">${n}</span>`).join('')}</div>
    <div class="sp"></div>
    <div class="rule"></div>
    <div class="pf">
      <div><span class="p p-line lower">30 h 31 min</span><span class="t-label">în Nibiru</span></div>
      <div><span class="p p-line lower">18</span><span class="t-label">artiști</span></div>
      <div><span class="p p-line lower">4</span><span class="t-label">seri</span></div>
    </div>
  </div>`;

const FRAMES = {
  opening: {
    pal: 'noapte',
    html: () => `
      <div class="marquee" aria-hidden="true"></div>
      <span class="p p-hero">Ai fost acolo.</span>
      <span class="t-lead">10–13 iulie, 4 seri și ce ai făcut în ele.</span>`,
  },
  time: {
    pal: 'roz',
    html: () => {
      const longest = Math.max(...DATA.nights.map((n) => n.minutes));
      const cols = DATA.nights.map((n) => `
        <div class="col"><div class="area"><span class="t-label em num">${n.time}</span><i class="${n.minutes === longest ? 'top' : ''}" data-r="${n.minutes / longest}"></i></div><span class="p p-line">${n.day}</span></div>`).join('');
      return `
        <span class="t-title">Ai stat în Nibiru</span>
        <span class="p p-figure giant">30</span>
        <span class="p p-title">de ore și 31 de minute</span>
        <div class="chart">${cols}</div>
        <span class="t-lead" style="margin-top:var(--l)">Cea mai lungă a fost seara de sâmbătă.</span>`;
    },
  },
  topArtist: {
    pal: 'indigo',
    html: () => `
      <span class="t-title">Cel mai mult ai stat la</span>
      <div class="echo" data-name="Yeat" aria-label="Yeat"></div>
      <span class="p p-title lower">1 h 48 min</span>
      <span class="t-lead">la Main Stage, în intervalul concertului</span>`,
  },
  ranking: {
    pal: 'hartie',
    html: () => {
      const roles = ['p-hero', 'p-title', 'p-title', 'p-title', 'p-line', 'p-line', 'p-line'];
      const rows = DATA.artists.map(([n, t], i) => `<div><span class="p ${roles[i]}">${n}</span><span class="t-time em">${t}</span></div>`).join('');
      return `
        <span class="p p-title accent">Ai prins 18 artiști</span>
        <div class="rank">${rows}</div>
        <span class="t-lead">Și încă 11, fiecare cel puțin 10 minute.</span>`;
    },
  },
  favourites: {
    pal: 'lila',
    html: () => {
      const rows = DATA.favourites.map(([n, seen]) => `<div class="${seen ? '' : 'missed'}">${sym(seen ? 'checkmark.circle.fill' : 'minus.circle', 'xl')}<span class="p p-title">${n}</span></div>`).join('');
      return `
        <span class="t-title">Din favoriții tăi ai prins</span>
        <span class="p p-figure">5 din 6</span>
        <div class="favs">${rows}</div>
        <span class="t-lead">Restul rămân pe lista pentru data viitoare.</span>`;
    },
  },
  zones: {
    pal: 'noapte',
    html: () => `
      <span class="p p-title two">Unde ți-ai<br>petrecut timpul</span>
      <div class="blocks">${DATA.zones.map((z) => `
        <div class="block pal-${z.pal}${z.big ? ' big' : ''}" style="flex-grow:${z.minutes}"><span class="p ${z.big ? 'p-hero' : 'p-line'}">${z.name}</span><span class="t-heading num">${z.time}</span></div>`).join('')}
      </div>`,
  },
  night: {
    pal: 'indigo',
    html: () => {
      const rows = DATA.nights.map((n) => `<div class="tl"><span class="p p-line">${n.day}</span><div class="track"><i style="left:${(n.from / 720 * 100).toFixed(2)}%;width:${((n.to - n.from) / 720 * 100).toFixed(2)}%"></i><b></b></div></div>`).join('');
      return `
        <span class="t-title">Cel mai târziu ai plecat la</span>
        <span class="p p-figure accent">05:37</span>
        <span class="t-lead">după seara de sâmbătă</span>
        <div class="timeline">${rows}<div class="axis t-label num"><span>18:00</span><span>00:00</span><span>06:00</span></div></div>
        <span class="t-lead">50% din timpul tău a fost după miezul nopții.</span>`;
    },
  },
  profile: {
    pal: 'albastru',
    html: () => `
      <span class="t-title">Profilul tău</span>
      <span class="p p-hero" style="margin-top:var(--m)">Mereu<br>la scenă</span>
      <span class="t-lead reason">69% din timpul tău în Nibiru a fost la o scenă.</span>
      <div class="rings" aria-hidden="true"></div>`,
  },
  summary: {
    pal: 'noapte',
    html: () => `${posterCard()}
      <div class="btn primary">${sym('square.and.arrow.up')}Trimite afișul</div>`,
  },
};

const ORDER = ['opening', 'time', 'topArtist', 'ranking', 'favourites', 'zones', 'night', 'profile', 'summary'];

/** Un telefon cu un cadru. size: '' (iPhone 17), 'se', 'max'. hit: conturul zonei de atingere a lui X. */
function storyPhone(key, { size = '', hit = false, extra = '' } = {}) {
  const index = ORDER.indexOf(key);
  const frame = FRAMES[key];
  const segs = ORDER.map((_, j) => `<div class="bar"><i style="width:${j <= index ? 100 : 0}%"></i></div>`).join('');
  // Pauza apare doar cât cadrele trec singure: nu pe afiș și nu cu „Reducere mișcare”.
  const pause = key === 'summary' || extra.includes('reduced') ? '' : `<span class="icon-btn">${sym('pause.fill')}</span>`;
  return `<div class="phone story pal-${frame.pal} ${size} f-${key} ${extra}">${STATUS}
    <div class="screen">
      <div class="chrome"><div class="segs">${segs}</div>
        <div class="ctl"><span class="sim on-color">Date simulate</span>${pause}<span class="icon-btn${hit ? ' hit' : ''}">${sym('xmark')}</span></div>
      </div>
      <div class="frame">${frame.html()}</div>
    </div>
    <div class="home"></div></div>`;
}

/** Ce depinde de mărimea reală: rândurile bannerului, coloanele, numele repetat, undele. */
function layoutStories(root = document) {
  root.querySelectorAll('.marquee').forEach((m) => {
    m.innerHTML = '';
    const probe = document.createElement('div');
    probe.innerHTML = `<span class="p p-hero">${DATA.event}</span>`;
    m.appendChild(probe);
    const rowHeight = probe.getBoundingClientRect().height;
    const rows = Math.max(1, Math.floor(m.getBoundingClientRect().height / rowHeight));
    const offsets = [-40, -230, -120, -300, -70, -190, -260, -20, -150];
    m.innerHTML = Array.from({ length: rows }, (_, r) => {
      const text = `${DATA.event}&nbsp;&nbsp;&nbsp;`.repeat(4);
      return `<div class="${r === Math.floor(rows / 2) ? 'main' : 'faded'}"><span class="p p-hero" style="display:inline-block;translate:${offsets[r % offsets.length]}px">${text}</span></div>`;
    }).join('');
  });

  root.querySelectorAll('.chart').forEach((c) => {
    c.querySelectorAll('.area').forEach((a) => {
      const label = a.querySelector('span').getBoundingClientRect().height;
      const gap = parseFloat(getComputedStyle(a).rowGap) || 0;
      const room = a.getBoundingClientRect().height - label - gap;
      const bar = a.querySelector('i');
      bar.style.height = `${Math.max(4, room * parseFloat(bar.dataset.r))}px`;
    });
  });

  // Ca în `PosterEcho`: de câte ori încape numele pe înălțime (cel mult 6), iar locul rămas se umple
  // întinzând literele în înălțime, cel mult 1,4.
  root.querySelectorAll('.echo').forEach((e) => {
    const name = e.dataset.name;
    e.innerHTML = `<div><span class="p p-figure giant">${name}</span></div>`;
    const rowHeight = e.firstChild.getBoundingClientRect().height;
    const room = e.getBoundingClientRect().height;
    const rows = Math.max(1, Math.min(6, Math.floor(room / rowHeight)));
    const stretch = Math.min(1.4, Math.max(1, room / (rowHeight * rows)));
    const main = Math.floor(rows / 2);
    e.innerHTML = Array.from({ length: rows }, (_, r) =>
      `<div style="height:${rowHeight * stretch}px"><span class="p p-figure giant ${r === main ? 'accent' : 'faded'}" style="transform:scaleY(${stretch.toFixed(3)})">${name}</span></div>`).join('');
  });

  // Afișul arată patru artiști; unde nu încap (iPhone SE), trei, ca `ViewThatFits` din cadrul cu artiști.
  root.querySelectorAll('.frame > .poster').forEach((p) => {
    const names = p.querySelectorAll('.pa > .p');
    if (p.scrollHeight > p.clientHeight + 0.5 && names.length > 3) names[names.length - 1].remove();
  });

  // Ca în `SoundRings`: centrul e la 30 pt sub marginea de jos, raza cea mai mare ajunge sub text.
  root.querySelectorAll('.rings').forEach((r) => {
    const { width: w, height: h } = r.getBoundingClientRect();
    const step = w * 0.125;
    const count = Math.max(1, Math.floor((h + 30) / step));
    const stroke = step * 0.34;
    let circles = '';
    for (let i = 0; i < count; i++) {
      const radius = h + 30 - (count - 1 - i) * step;
      circles += `<circle cx="${w / 2}" cy="${h + 30}" r="${radius - stroke / 2}" fill="none" stroke="currentColor" stroke-width="${stroke}"/>`;
    }
    r.innerHTML = `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none">${circles}</svg>`;
  });
}

/** Pune telefoanele în locurile marcate cu data-story și așază ce depinde de mărime. */
function buildBoard() {
  document.querySelectorAll('[data-story]').forEach((slot) => {
    slot.outerHTML = storyPhone(slot.dataset.story, {
      size: slot.dataset.size || '',
      hit: slot.hasAttribute('data-hit'),
      extra: slot.dataset.extra || '',
    });
  });
  document.querySelectorAll('[data-export]').forEach((slot) => { slot.outerHTML = posterCard('export'); });
  return document.fonts.ready.then(() => { layoutStories(); document.body.dataset.ready = '1'; });
}
