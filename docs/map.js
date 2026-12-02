/* 연곡솔향기 캠핑장 약도.
   캠핑장 안내도의 배치를 참고해 새로 그린 그림이다. 좌표는 그 안내도 그림의 화소 값을 기준으로 잡았고,
   자리끼리 겹치지 않도록 조금씩 옮긴 곳이 있어 실제 위치와 완전히 같지는 않다.
   A, B구역 자리 이름은 예약 사이트가 주는 이름(A101, B201 …)과 같아야 한다(test_check.py가 대조한다). */
(function () {
  'use strict';

  // 확인 대상 자리의 가운데 좌표
  const SITES = {
    A101: [1001, 523], A102: [1025, 471], A103: [1055, 522], A104: [1095, 490], A105: [1192, 461], A106: [1243, 471],
    A107: [1294, 479], A108: [1330, 506], A109: [1010, 388], A110: [1045, 354], A111: [1116, 406], A112: [1140, 371],
    A113: [1174, 403], A114: [1187, 353], A115: [1221, 386], A116: [1236, 347], A117: [1265, 407], A118: [1335, 402],
    A119: [1320, 366], A120: [1385, 436], A121: [1372, 355], A122: [1419, 406], A123: [1419, 356], A124: [1460, 381],
    A125: [1490, 461], A126: [1494, 421], A127: [1506, 379], A128: [1540, 446], A129: [1547, 396], A130: [1530, 349],
    A131: [1583, 478], A132: [1588, 424], A133: [1576, 360], A134: [1616, 376], A135: [1605, 323], A136: [1655, 432],
    A137: [1657, 377], A138: [1129, 272], A139: [1174, 271], A140: [1222, 267], A141: [1248, 298], A142: [1137, 226],
    A143: [1312, 265], A144: [1349, 223], A145: [1362, 291], A146: [1447, 273], A147: [1677, 220], A148: [1730, 223],
    A149: [1696, 267], A150: [1741, 267], A151: [1778, 286], A152: [1714, 320], A153: [1765, 314],
    B201: [934, 412], B202: [930, 336], B203: [890, 454], B204: [894, 411], B205: [848, 457], B206: [838, 484],
    B207: [906, 381], B208: [871, 294], B209: [855, 325], B210: [832, 294], B211: [830, 375], B212: [814, 405],
    B213: [790, 480], B214: [799, 343], B215: [793, 297], B216: [769, 388], B217: [756, 357], B218: [750, 437],
    B219: [752, 297], B220: [730, 409], B221: [713, 300], B222: [714, 343], B223: [687, 402], B224: [674, 312],
    B225: [676, 377], B226: [675, 346], B227: [609, 373], B228: [614, 300], B229: [570, 369], B230: [570, 310],
    B231: [570, 340], B232: [507, 341], B233: [508, 395], B234: [466, 341], B235: [461, 403], B236: [427, 378],
    B237: [412, 410], B238: [410, 326], B239: [361, 414], B240: [367, 336], B241: [320, 430], B242: [993, 591],
    B243: [1035, 627], B244: [1038, 571], B245: [1080, 608], B246: [1091, 567],
  };
  const SITE_W = 36, SITE_H = 22;

  // 구역 바닥. 조각 사이의 틈이 길로 보인다.
  const BLOCKS = {
    A: [
      [[1107, 206], [1280, 203], [1282, 312], [1190, 326], [1107, 328]],
      [[1289, 203], [1384, 203], [1384, 248], [1538, 248], [1538, 201], [1640, 199], [1644, 286], [1560, 296], [1536, 312], [1500, 298], [1440, 290], [1396, 306], [1289, 312]],
      [[1654, 199], [1801, 197], [1801, 386], [1764, 362], [1716, 348], [1694, 344], [1692, 304], [1654, 288]],
      [[986, 336], [1088, 330], [1084, 404], [986, 410]],
      [[1098, 340], [1190, 334], [1284, 322], [1290, 424], [1210, 430], [1150, 426], [1094, 418]],
      [[1296, 320], [1396, 314], [1440, 298], [1500, 306], [1536, 322], [1562, 304], [1644, 294], [1684, 306], [1690, 350], [1684, 400], [1698, 440], [1688, 474], [1640, 502], [1560, 512], [1480, 500], [1398, 498], [1380, 472], [1348, 444], [1298, 432]],
      [[980, 424], [1090, 422], [1150, 438], [1210, 446], [1290, 436], [1344, 452], [1374, 480], [1384, 500], [1348, 530], [1306, 534], [1240, 527], [1172, 514], [1124, 522], [1050, 537], [978, 546]],
    ],
    B: [
      [[294, 308], [518, 308], [536, 326], [536, 356], [294, 356]],
      [[292, 396], [326, 364], [538, 364], [546, 406], [436, 432], [292, 462]],
      [[548, 292], [596, 280], [646, 280], [650, 300], [648, 398], [600, 390], [550, 402]],
      [[652, 276], [905, 270], [905, 285], [851, 421], [778, 454], [700, 448], [652, 412]],
      [[915, 283], [956, 283], [956, 426], [863, 426]],
      [[764, 470], [856, 436], [940, 436], [912, 462], [868, 500], [764, 500]],
      [[966, 560], [1118, 542], [1120, 650], [1012, 652], [966, 612]],
    ],
  };

  // 확인하지 않는 구역(번호 없이 흐리게 그린다)
  const OTHER_BLOCKS = [
    [[1809, 198], [1936, 194], [1936, 436], [1862, 436], [1809, 398]],                                   // G 글램핑
    [[484, 430], [612, 404], [652, 416], [694, 470], [712, 560], [700, 612], [640, 596], [484, 548]],    // I 희망하우스
  ];
  const PADS = [[304, 200, 214, 106], [680, 204, 206, 52], [1389, 206, 144, 38], [572, 210, 100, 70], [970, 226, 100, 68]];
  const OTHER_SITES = {
    flat: [  // C 자연형, G 글램핑, I 희망하우스
      [1150, 548], [1145, 588], [1188, 575], [1235, 582], [1198, 610], [1272, 557], [1302, 592], [1385, 562], [1393, 530],
      [1433, 583], [1440, 527], [1485, 552], [1531, 540], [1582, 541], [1553, 570], [1634, 552], [1707, 500], [1740, 464],
      [1795, 492], [1810, 530], [1748, 389], [1796, 411],
      [1830, 208], [1894, 207], [1830, 240], [1903, 241], [1832, 272], [1894, 287], [1846, 316], [1830, 346], [1846, 381], [1905, 385],
      [527, 441], [578, 438], [624, 438], [531, 473], [581, 472], [653, 470], [518, 507], [574, 525],
    ],
    tall: [  // D 카라반, E 자동차 캠핑, H 카라반
      [694, 230], [738, 230], [783, 230], [828, 230], [871, 230], [503, 280], [467, 280], [429, 280], [392, 280],
      [399, 227], [425, 227], [451, 227], [476, 227], [503, 227], [318, 280], [356, 280],
      [318, 227], [345, 227], [371, 227],
    ],
  };

  const PATHS = [
    'M300 201 L1945 190',
    'M962 200 L958 300 L962 436 L952 548 L948 600',
    'M286 300 L286 508',
    'M286 464 L540 412 L650 414 L700 452 L776 462 L852 430 L960 436',
    'M542 264 L960 262', 'M542 264 L542 408',
    'M776 462 L833 520 L897 577',
    'M1700 444 L1790 462 L1945 508',
  ];
  const FACILITIES = [
    ['toilet', 623, 228], ['toilet', 985, 242], ['toilet', 1406, 225], ['toilet', 246, 386],
    ['shower', 587, 228], ['shower', 1055, 242], ['shower', 1476, 225],
    ['kitchen', 311, 346], ['kitchen', 1511, 225],
    ['water', 621, 336], ['water', 862, 354], ['water', 326, 390], ['water', 985, 278], ['water', 1139, 481], ['water', 1457, 331], ['water', 1650, 316],
    ['recycle', 657, 264], ['recycle', 937, 370], ['recycle', 1169, 500], ['recycle', 1673, 347],
    ['parking', 735, 563], ['parking', 950, 658], ['parking', 1800, 160],
  ];
  const FACILITY_NAMES = { toilet: ['화', '화장실'], shower: ['샤', '샤워장'], kitchen: ['취', '취사장'], water: ['물', '음수대'], recycle: ['분', '분리수거장'], parking: ['P', '주차장'] };
  const TREES = [
    [1012, 300], [1042, 314], [1072, 298], [236, 300], [222, 344], [250, 452], [226, 500], [340, 494], [404, 506], [452, 474],
    [376, 530], [742, 512], [776, 560], [812, 600], [740, 616], [1240, 618], [1340, 606], [1570, 606], [1600, 584],
    [1672, 540], [1766, 520], [1860, 476], [1890, 462], [1762, 432], [1150, 636], [1690, 566],
  ];
  // [문구, x, y, 종류]
  const LABELS = [
    ['A구역', 1470, 178, 'zone A'], ['B구역', 928, 236, 'zone B'], ['B구역', 1046, 668, 'zone B small'],
    ['관리사무소', 898, 556, 'place'], ['매점', 850, 598, 'place'], ['정문', 936, 628, 'place'], ['후문', 262, 524, 'place'], ['숲속놀이터', 812, 532, 'place'],
    ['C구역 자연형', 1500, 614, 'note'], ['D구역 카라반', 783, 192, 'note'], ['D, E, H구역', 410, 190, 'note'], ['G구역 글램핑', 1872, 180, 'note'], ['희망하우스', 584, 566, 'note'],
    ['동  해', 1075, 146, 'sea'], ['‹ 주문진 방향', 216, 600, 'dir start'], ['경포 방향 ›', 1932, 652, 'dir end'],
  ];

  const VIEWS = { all: [205, 118, 1740, 560], A: [968, 158, 842, 396], B: [278, 172, 856, 502] };
  // 화면이 좁아도 자리 번호가 읽히는 최소 배율(이보다 작아지면 옆으로 밀어서 본다)
  const MIN_SCALE = { all: 0.56, A: 0.9, B: 0.9 };
  const MAX_HEIGHT = 620;

  const NS = 'http://www.w3.org/2000/svg';
  const sv = (tag, attrs, ...kids) => {
    const node = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) if (v != null) node.setAttribute(k, v);
    for (const kid of kids.flat()) if (kid != null) node.append(kid);
    return node;
  };

  // 꼭짓점을 둥글린 다각형
  function rounded(pts, r) {
    const cut = (p, q) => {
      const dx = q[0] - p[0], dy = q[1] - p[1], len = Math.hypot(dx, dy) || 1, t = Math.min(r, len / 2) / len;
      return `${(p[0] + dx * t).toFixed(1)} ${(p[1] + dy * t).toFixed(1)}`;
    };
    return pts.map((p, i) => {
      const prev = pts[(i + pts.length - 1) % pts.length], next = pts[(i + 1) % pts.length];
      return `${i ? 'L' : 'M'}${cut(p, prev)} Q${p[0]} ${p[1]} ${cut(p, next)}`;
    }).join(' ') + ' Z';
  }

  function label([text, x, y, kind]) {
    if (kind.startsWith('zone') || kind === 'place') {
      const small = kind.includes('small'), size = kind === 'place' ? 12.5 : small ? 12 : 14;
      const w = [...text].length * size * 0.96 + 16, h = size + 9;
      return sv('g', { class: `m-pill ${kind}` },
        sv('rect', { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: h / 2 }),
        sv('text', { x, y, dy: '.36em', 'text-anchor': 'middle', 'font-size': size }, text));
    }
    const anchor = kind.includes('start') ? 'start' : kind.includes('end') ? 'end' : 'middle';
    return sv('text', { class: `m-text ${kind.split(' ')[0]}`, x, y, 'text-anchor': anchor, 'xml:space': 'preserve' }, text);
  }

  function build(svg, wrap) {
    const sites = new Map();
    let view = 'all', anim = 0;

    svg.setAttribute('viewBox', VIEWS.all.join(' '));
    svg.setAttribute('preserveAspectRatio', 'xMidYMid meet');
    svg.append(
      sv('rect', { class: 'm-ground', x: 0, y: 0, width: 2200, height: 900 }),
      sv('rect', { class: 'm-sea', x: 0, y: 0, width: 2200, height: 166 }),
      sv('path', { class: 'm-sand', d: 'M0 166 Q300 150 620 162 T1240 158 T1860 156 T2200 160 L2200 196 L0 204 Z' }),
      sv('g', { class: 'm-wave' }, [[330, 138], [720, 150], [1340, 136], [1700, 148], [1880, 134], [520, 132]].map(([x, y]) =>
        sv('path', { d: `M${x} ${y} q9 -7 18 0 t18 0 t18 0` }))),
      sv('path', { class: 'm-land', d: rounded([[150, 200], [1990, 186], [1990, 512], [1640, 585], [1335, 662], [1000, 668], [700, 640], [480, 560], [150, 548]], 30) }),
      sv('path', { class: 'm-plaza', d: rounded([[866, 606], [948, 584], [990, 700], [880, 700]], 14) }),
      sv('g', { class: 'm-path' }, PATHS.map((d) => sv('path', { d }))),
      sv('g', { class: 'm-pad' }, PADS.map(([x, y, w, h]) => sv('rect', { x, y, width: w, height: h, rx: 9 }))),
      sv('g', { class: 'm-tree' }, TREES.map(([x, y]) => sv('path', { d: 'M0 -11 L6 -2 H3 L8 6 H1.5 V10 H-1.5 V6 H-8 L-3 -2 H-6 Z', transform: `translate(${x} ${y})` }))),
      sv('g', { class: 'm-block O' }, OTHER_BLOCKS.map((p) => sv('path', { d: rounded(p, 10) }))),
      ...['A', 'B'].map((z) => sv('g', { class: `m-block ${z}` }, BLOCKS[z].map((p) => sv('path', { d: rounded(p, 9) })))),
      sv('g', { class: 'm-other' },
        OTHER_SITES.flat.map(([x, y]) => sv('rect', { x: x - 15, y: y - 9, width: 30, height: 18, rx: 5 })),
        OTHER_SITES.tall.map(([x, y]) => sv('rect', { x: x - 10, y: y - 22, width: 20, height: 44, rx: 5 }))),
      sv('g', { class: 'm-fac' }, FACILITIES.map(([kind, x, y]) => sv('g', { class: kind },
        sv('title', {}, FACILITY_NAMES[kind][1]),
        kind === 'parking' ? sv('rect', { x: x - 11, y: y - 11, width: 22, height: 22, rx: 6 }) : sv('circle', { cx: x, cy: y, r: 10.5 }),
        sv('text', { x, y, dy: '.36em', 'text-anchor': 'middle' }, FACILITY_NAMES[kind][0])))),
      sv('g', { class: 'm-labels' }, LABELS.map(label)));

    const layer = sv('g', { class: 'm-sites' });
    for (const [name, [x, y]] of Object.entries(SITES)) {
      const g = sv('g', { class: 'site', 'data-name': name, 'data-zone': name[0] },
        sv('title', {}, name),
        sv('rect', { class: 'halo', x: x - SITE_W / 2 - 4, y: y - SITE_H / 2 - 4, width: SITE_W + 8, height: SITE_H + 8, rx: 10 }),
        sv('rect', { class: 'box', x: x - SITE_W / 2, y: y - SITE_H / 2, width: SITE_W, height: SITE_H, rx: 6 }),
        sv('text', { x, y, dy: '.36em' }, name.slice(1)));
      sites.set(name, g);
      layer.append(g);
    }
    svg.append(layer);

    const box = () => VIEWS[view];
    // 그림 크기를 정한다. 좁은 화면에서는 최소 배율을 지키고 옆으로 밀어서 보게 한다.
    function fit() {
      const [, , w, h] = box();
      const room = wrap.clientWidth;
      const width = Math.max(room, Math.round(w * MIN_SCALE[view]));
      svg.style.width = width + 'px';
      svg.style.height = Math.min(Math.round(width * h / w), width > room ? 1e4 : MAX_HEIGHT) + 'px';
    }
    function scale() {
      const [, , w, h] = box(), r = svg.getBoundingClientRect();
      return Math.min(r.width / w, r.height / h);
    }
    // 가로로 밀 수 있을 때 그 지점이 가운데 오도록 민다
    function centerOn(x) {
      if (wrap.scrollWidth <= wrap.clientWidth + 1) return;
      const [vx, , vw] = box();
      wrap.scrollLeft = (x - vx) / vw * wrap.scrollWidth - wrap.clientWidth / 2;
    }
    function setView(name, { animate = true, focus = null } = {}) {
      if (!VIEWS[name]) return;
      const from = (svg.getAttribute('viewBox') || '').split(' ').map(Number), to = VIEWS[name];
      view = name;
      fit();
      cancelAnimationFrame(anim);
      const still = !animate || from.length !== 4 || matchMedia('(prefers-reduced-motion: reduce)').matches;
      const done = () => { svg.setAttribute('viewBox', to.join(' ')); centerOn(focus != null ? focus : to[0] + to[2] / 2); };
      if (still) return done();
      centerOn(focus != null ? focus : to[0] + to[2] / 2);
      const t0 = performance.now();
      const step = (now) => {
        const t = Math.min(1, (now - t0) / 260), e = 1 - Math.pow(1 - t, 3);
        svg.setAttribute('viewBox', from.map((v, i) => (v + (to[i] - v) * e).toFixed(1)).join(' '));
        if (t < 1) anim = requestAnimationFrame(step); else done();
      };
      anim = requestAnimationFrame(step);
    }
    // 창 크기뿐 아니라 세로 막대가 생겨 폭이 줄 때도 다시 맞춘다
    if (window.ResizeObserver) new ResizeObserver(fit).observe(wrap); else addEventListener('resize', fit);
    fit();

    // 화면의 한 점에서 가장 가까운 자리(손가락으로 누를 때 조금 빗나가도 잡히게 한다)
    function nearest(clientX, clientY, reach = 30) {
      const ctm = svg.getScreenCTM();
      if (!ctm) return null;
      const pt = svg.createSVGPoint();
      pt.x = clientX; pt.y = clientY;
      const p = pt.matrixTransform(ctm.inverse());
      let best = null, bestD = reach;
      for (const [name, [x, y]] of Object.entries(SITES)) {
        const d = Math.hypot((x - p.x) * 0.8, y - p.y);  // 자리가 가로로 길어서 가로 거리를 조금 덜 친다
        if (d < bestD) { best = name; bestD = d; }
      }
      return best;
    }

    return {
      sites, setView, fit, scale, nearest,
      get view() { return view; },
      inView: (name) => { const [x, y] = SITES[name], [vx, vy, vw, vh] = box(); return x > vx && x < vx + vw && y > vy && y < vy + vh; },
      focus: (name) => centerOn(SITES[name][0]),
    };
  }

  window.CampMap = { SITES, VIEWS, FACILITY_NAMES, build };
})();
