/**
 * Facet home. The DOM is the reading and interaction layer. WebGL adds glass
 * and a high-resolution print of the same content, with one UV space per slab.
 * All financial text comes from the supplied snapshot.
 */
const FONT = '"Facet Inter", "PingFang SC", "Microsoft YaHei", "Noto Sans SC", sans-serif';
const MARK = [
  ['M2 2H9L18.6 17.2L2 27Z', 1],
  ['M11.4 2H30V10L20.3 16.2Z', 0.78],
  ['M21 18.1L30 12.4V30H13.8Z', 0.93],
  ['M2 29.4L17.7 20.2L11.4 30H2Z', 0.6],
];
const TOPICS = [
  [
    'overview',
    '市场温度',
    '结合多平台散户情绪与 A 股交易情绪，衡量市场冷热。任一核心维度样本不足时，暂停发布综合分。',
  ],
  [
    'social',
    '小红书指数',
    '分开观察样本中的炒股讨论量和追涨、怕踏空等表达。样本只代表采集范围，发帖意向也未必转化为持仓。',
  ],
  [
    'views',
    '李大霄观点',
    '依据可核验的本人公开发言，按首次发布时间记录观点方向、条件和期限。没有新发言时留空。',
  ],
  [
    'valuation',
    '沪深 300 估值',
    '通过滚动市盈率、市净率及其历史分位，观察指数在可用历史区间内的相对估值。',
  ],
  [
    'fear',
    '恐惧与贪婪',
    '用价格动量、波动率等可用交易数据评估 A 股情绪。分数越高表示情绪越热，海外波动率单独列示。',
  ],
];
const NAV = [
  ['overview', '市场总览'],
  ['frenzy', '散户狂热'],
  ['backtest', '历史回测'],
  ['sources', '数据来源'],
  ['ai', 'AI 解读'],
];
const EMPTY = /^(?:[-–—…]*|N\/A|null|undefined|NaN)$/i;
const clamp = (x, lo = 0, hi = 1) => Math.max(lo, Math.min(hi, x));
const clean = (s) => (s == null ? '' : String(s).trim());
const hasValue = (s) => !EMPTY.test(clean(s));
const missing = '等待样本';
const PI = Math.PI;
const TAU = PI * 2;
const DEG = PI / 180;

function snapshot(input) {
  const list = Array.isArray(input) ? input : [];
  return TOPICS.map(([key, fallback]) => {
    const item = list.find((row) => row?.key === key) || {};
    return {
      key,
      label: clean(item.label) || fallback,
      value: hasValue(item.value) ? clean(item.value) : '',
      caption: clean(item.caption),
      asof: clean(item.asof),
      benchmark: clean(item.benchmark),
      price: clean(item.price),
      change: clean(item.change),
    };
  });
}

function el(tag, className, content) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (content != null) node.textContent = content;
  return node;
}

function control(key, className, label) {
  const button = key === 'terms' || key === 'back';
  const node = el(button ? 'button' : 'a', className, label);
  if (button) node.type = 'button';
  else {
    node.href = '#' + key;
    node.draggable = false;
  }
  node.dataset.facetAction = key;
  return node;
}

function summary(item) {
  if (hasValue(item.price) && item.benchmark) {
    return [item.benchmark, item.price, hasValue(item.change) ? item.change : '']
      .filter(Boolean)
      .join('   ');
  }
  return item.caption || (item.value ? '社交情绪与交易情绪' : '核心样本不足，综合分暂缺');
}

function dateLabel(items) {
  const d = items[0].asof;
  return /^\d{4}-\d{2}-\d{2}$/.test(d) ? d.replaceAll('-', '.') : d;
}

function termsPage() {
  const page = el('section', 'facet-defs');
  page.setAttribute('aria-label', '指标释义');
  const column = el('div', 'facet-column');
  const title = el('h2', '', '五个指标，读懂市场温度。');
  title.tabIndex = -1;
  column.append(title);
  for (const [, label, description] of TOPICS) {
    const p = el('p');
    p.append(el('strong', '', label), ' — ' + description);
    column.append(p);
  }
  page.append(column);
  return page;
}

// This view also works when WebGL is disabled by the browser or system.
function staticHome(items) {
  const home = el('div', 'facet-flat');
  const nav = el('nav', 'facet-flat-nav');
  nav.setAttribute('aria-label', '主要导航');
  const brand = el('span', 'facet-brand');
  brand.innerHTML =
    '<svg viewBox="0 0 32 32" fill="currentColor" aria-hidden="true">' +
    MARK.map(([d, a]) => '<path d="' + d + '" opacity="' + a + '"/>').join('') +
    '</svg>';
  brand.append('棱镜', el('b', '', 'FACET'));
  nav.append(brand);
  for (const [key, label] of NAV) nav.append(control(key, '', label));
  const grid = el('div', 'facet-flat-grid');
  const lead = el('section', 'facet-flat-lead');
  const first = items[0];
  const eyebrow = el('p', 'facet-eyebrow', 'A-SHARE MARKET');
  const intro = control('overview', 'facet-flat-intro');
  const hasQuote = hasValue(first.price) && first.benchmark;
  intro.append(eyebrow, el('h1', '', first.label));
  if (first.value || !hasQuote) {
    intro.append(el('strong', '', first.value || missing), el('p', '', summary(first)));
  } else {
    intro.append(el('strong', 'facet-flat-price', summary(first)), el('p', '', first.caption || '综合分暂缺，等待样本'));
  }
  const actions = el('div', 'facet-flat-actions');
  actions.append(control('overview', 'facet-cta', '查看总览  ↗'), control('terms', '', '指标释义  →'));
  lead.append(intro, actions, el('small', '', dateLabel(items)));
  grid.append(lead);
  for (const item of items.slice(1)) {
    const link = control(item.key, 'facet-flat-card');
    link.append(
      el('h2', '', item.label),
      el('strong', '', item.value || '—'),
      el('p', '', item.caption || (item.value ? item.asof : missing)),
    );
    grid.append(link);
  }
  home.append(nav, grid);
  return home;
}

/**
 * @param {HTMLElement} host Viewport element, with hero.css loaded by the host.
 * @param {Array} initialItems Market snapshot, indexed by key.
 * @param {(key:string)=>void} navigate Called after the departure animation.
 */
export function createHero(host, initialItems, navigate) {
  const root = el('div', 'facet-root');
  const paper = termsPage();
  const back = control('back', 'facet-back', '← 返回');
  const flat = el('div', 'facet-static');
  const plane = el('div', 'facet-hit');
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  let items = snapshot(initialItems);
  let visible = false,
    destroyed = false,
    unsupported = false,
    definitions = false;
  let stage = null,
    engine = null,
    listeners = null,
    generation = 0,
    loadingTimer;
  host.append(root);
  root.append(flat, plane, paper, back);

  function drawStatic() {
    flat.replaceChildren(staticHome(items));
  }
  function glossary(open, animate) {
    definitions = open;
    root.classList.toggle('facet-reading', open);
    flat.inert = plane.inert = open;
    paper.inert = back.inert = !open;
    if (open) {
      paper.scrollTop = 0;
      paper.querySelector('h2').focus({ preventScroll: true });
    } else if (animate) {
      const button = (stage ? plane : flat).querySelector('[data-facet-action="terms"]');
      button?.focus({ preventScroll: true });
    }
  }
  function action(key) {
    if (!visible || !key) return;
    if (key === 'back') {
      if (!definitions) return;
      glossary(false, true);
      stage?.returnHome();
      return;
    }
    if (definitions || stage?.leaving) return;
    if (key === 'terms') {
      glossary(true, true);
      stage?.depart(null);
    } else if (stage) stage.depart(() => navigate(key));
    else navigate(key);
  }
  function staticMode() {
    clearTimeout(loadingTimer);
    const pendingNavigation = stage?.after;
    stage?.dispose();
    stage = null;
    root.classList.remove('facet-loading', 'facet-live');
    plane.replaceChildren();
    drawStatic();
    if (visible && pendingNavigation) pendingNavigation();
  }
  function fail(error) {
    if (destroyed) return;
    unsupported = true;
    if (error) console.warn('已切换到静态市场首页。', error);
    staticMode();
  }
  async function start() {
    const id = ++generation;
    if (motion.matches || unsupported) return staticMode();
    if (stage) {
      stage.resume(definitions);
      return;
    }
    try {
      root.classList.add('facet-loading');
      clearTimeout(loadingTimer);
      loadingTimer = setTimeout(() => root.classList.remove('facet-loading'), 1300);
      engine ??= Promise.all([import('three'), import('three/addons/environments/RoomEnvironment.js')]);
      const [T, { RoomEnvironment }] = await engine;
      if (id !== generation || !visible) return;
      const canvas = el('canvas', 'facet-webgl');
      const context = canvas.getContext('webgl2', {
        alpha: true,
        antialias: true,
        powerPreference: 'high-performance',
      });
      if (!context) return fail();
      canvas.setAttribute('aria-hidden', 'true');
      stage = new GlassStage({
        T,
        RoomEnvironment,
        root,
        plane,
        back,
        canvas,
        context,
        items,
        action,
        fail,
      });
      stage.resume(definitions);
      clearTimeout(loadingTimer);
      root.classList.add('facet-live');
      root.classList.remove('facet-loading');
      flat.replaceChildren();
    } catch (error) {
      if (id === generation) fail(error);
    }
  }
  function click(event) {
    const node = event.target.closest('[data-facet-action]');
    if (node?.tagName === 'A' && (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey)) return;
    event.preventDefault();
    if (event.detail && !window.getSelection()?.isCollapsed) return;
    const key = node?.dataset.facetAction || stage?.pick(event);
    if (key) action(key);
  }
  function show() {
    if (visible || destroyed) return;
    visible = true;
    root.hidden = false;
    glossary(false, false);
    if (!stage) drawStatic();
    listeners = new AbortController();
    const opts = { signal: listeners.signal };
    root.addEventListener('click', click, opts);
    document.addEventListener(
      'keydown',
      (event) => {
        if (event.key === 'Escape' && definitions) action('back');
      },
      opts,
    );
    motion.addEventListener('change', start, opts);
    start();
  }
  function hide() {
    visible = false;
    generation++;
    clearTimeout(loadingTimer);
    listeners?.abort();
    stage?.pause();
    root.hidden = true;
  }
  function update(next) {
    items = snapshot(next);
    if (stage) stage.setItems(items);
    else if (visible) drawStatic();
  }
  function destroy() {
    hide();
    destroyed = true;
    stage?.dispose();
    stage = null;
    root.remove();
  }
  show();
  return { show, hide, update, destroy };
}

// The moving points are shared by adjoining cells. Portrait uses the same
// polygon topology, with x and y exchanged before converting to pixels.
const CUTS = [
  [0.22, 0],
  [0.515, 0],
  [0.84, 0],
  [0.34, 1],
  [0.865, 1],
  [0.385, 0.72],
  [0.48, 0.62],
  [0.716, 0.49],
];
function cells(layout, t, cursor, pressure) {
  const { pw, ph, portrait } = layout;
  const point = (u, v) => (portrait ? [v * pw, u * ph] : [u * pw, v * ph]);
  const moving = CUTS.map(([x, y], i) => {
    let u = x + 0.03 * Math.sin((t * TAU) / (12 + i * 0.98) + i * 2.49);
    let v = i < 5 ? y : y + 0.05 * Math.sin((t * TAU) / (19.4 - i * 1.1) + i * 2.12);
    if (pressure > 0) {
      const dx = u - (portrait ? cursor.v : cursor.u);
      const dy = v - (portrait ? cursor.u : cursor.v);
      const d = Math.hypot(dx, dy);
      const push = (pressure * 0.05 * clamp(1 - d / 0.6) ** 2) / Math.max(d, 0.055);
      u += dx * push;
      if (i >= 5) v += dy * push;
    }
    // Keep a small safe area for the digits along the two narrowest edges.
    // Only a combination of maximum drift and pointer pressure reaches it.
    if (i === 0) u = clamp(u, 0.189, 0.257);
    if (i === 1) u = clamp(u, 0.479, 0.552);
    if (i === 4) u = Math.min(0.902, u);
    if (i === 5) u = clamp(u, 0.354, 0.424);
    if (i === 6) u = Math.max(0.443, u);
    if (portrait && i === 7) u = Math.max(0.68, u);
    return point(u, v);
  });
  const [ab, bc, ce, ad, de, j0, j1, j2] = moving;
  return [
    [point(0, 0), ab, j0, ad, point(0, 1)],
    [ab, bc, j1, j0],
    [bc, ce, j2, j1],
    [j0, j1, j2, de, ad],
    [ce, point(1, 0), point(1, 1), de, j2],
  ];
}

function inset(points, distance) {
  let area = 0;
  const normals = points.map(([x, y], i) => {
    const [a, b] = points[(i + 1) % points.length];
    area += x * b - y * a;
    const r = Math.hypot(x - a, y - b);
    return [(y - b) / r, (a - x) / r];
  });
  return points.map(([x, y], i) => {
    const [a, b] = normals[(i + points.length - 1) % points.length];
    const [c, d] = normals[i];
    const s = (Math.sign(area) * distance) / Math.max(0.085, 1 + a * c + b * d);
    return [x + (a + c) * s, y + (b + d) * s];
  });
}

function rounded(T, polygon, cx, cy, radius) {
  const shape = new T.Shape();
  const n = polygon.length;
  const arcs = polygon.map(([x, y], i) => {
    const [x0, y0] = polygon[(i + n - 1) % n];
    const [x1, y1] = polygon[(i + 1) % n];
    const l0 = Math.hypot(x0 - x, y0 - y);
    const l1 = Math.hypot(x1 - x, y1 - y);
    const u = (x0 - x) / l0,
      v = (y0 - y) / l0;
    const a = (x1 - x) / l1,
      b = (y1 - y) / l1;
    const cos = clamp(u * a + v * b, -0.9999, 0.9999);
    const length = Math.min(l0 * 0.42, l1 * 0.42, radius * Math.sqrt((1 + cos) / (1 - cos)));
    return [
      x - cx + u * length,
      cy - y - v * length,
      x - cx,
      cy - y,
      x - cx + a * length,
      cy - y - b * length,
    ];
  });
  for (const [x, y, a, b, u, v] of arcs) {
    if (!shape.curves.length) shape.moveTo(x, y);
    else shape.lineTo(x, y);
    shape.quadraticCurveTo(a, b, u, v);
  }
  shape.closePath();
  return shape;
}

function makeGlass(stage, sliver) {
  const { T, glow, environment } = stage;
  const material = new T.MeshPhysicalMaterial({
    color: 0x17171b,
    roughness: 0.36,
    clearcoat: 0.7,
    clearcoatRoughness: 0.12,
    specularIntensity: 0.7,
    iridescence: sliver ? 0.35 : 0.55,
    iridescenceIOR: 1.3,
    iridescenceThicknessRange: [250, 650],
    envMap: environment.texture,
    envMapIntensity: 1,
  });
  // r169 overrides envMapIntensity with the scene setting when envMap is null.
  // Use the explicit PMREM so the scene's .42 and individual hover can coexist.
  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, {
      cursorWorld: glow.point,
      glowScale: glow.scale,
      glowAmount: sliver ? { value: 0 } : glow.amount,
      roomStrength: { value: stage.scene.environmentIntensity },
    });
    const varyings = 'varying vec3 facetWorld; varying vec3 facetNormal;\n';
    shader.vertexShader =
      varyings +
      shader.vertexShader.replace(
        '#include <worldpos_vertex>',
        [
          '#include <worldpos_vertex>',
          'facetWorld = (modelMatrix * vec4(transformed, 1.)).xyz;',
          'facetNormal = normal;',
        ].join('\n'),
      );
    shader.fragmentShader =
      varyings +
      ['uniform vec3 cursorWorld;', 'uniform float glowScale, glowAmount, roomStrength;'].join('\n') +
      '\n' +
      shader.fragmentShader
        .replace(
          '#include <lights_fragment_end>',
          [
            '#include <lights_fragment_end>',
            'reflectedLight.indirectDiffuse *= roomStrength;',
            'reflectedLight.indirectSpecular *= roomStrength;',
            'clearcoatSpecularIndirect *= roomStrength;',
          ].join('\n'),
        )
        .replace(
          '#include <opaque_fragment>',
          [
            // A soft box reflected in the bevel, with cooler reflected light on
            // the shaded edge. Local normals keep the glint off the printed face.
            'float nz = abs(facetNormal.z);',
            'float rim = smoothstep(.03, .93, nz) * (1. - smoothstep(.965, 1., nz));',
            'float facing = dot(normalize(facetNormal + vec3(.001)), vec3(-.6,.8,0.));',
            'float streak = .5 + .5 * sin(dot(facetWorld.xy,vec2(.013,.017)));',
            'vec3 spectrum = mix(vec3(.66,.56,.91), vec3(.57,.87,.81), streak);',
            'outgoingLight += rim * spectrum * (.09 + .32 * (facing + .77) + .30 * streak);',
            'outgoingLight += (1. - nz) * spectrum * (.028 + .044 * streak);',
            // Broad studio reflections in view space. The specular band follows
            // the normal as the mouse tips each piece, rather than the pointer.
            'vec3 reflected = reflect(-normalize(vViewPosition), normal);',
            'vec2 q = reflected.xy / max(reflected.z, .72);',
            'vec2 box = (q - vec2(-.23,.25)) * vec2(2.3,4.2);',
            'float soft = exp(-dot(box, box));',
            'float band = dot(q,vec2(-.65,.81)) - .31;',
            'float strip = exp(-band*band*120.);',
            'float bottom = smoothstep(-.04,.41,q.x*.63 - q.y);',
            'float tiltStrength = max(0., envMapIntensity - 1.);',
            'outgoingLight += vec3(.0045,.004,.0075) + vec3(.014,.013,.022) * soft;',
            'outgoingLight += vec3(.008,.007,.011) * strip + vec3(.009,.008,.016) * bottom;',
            'outgoingLight += tiltStrength * mix(vec3(.06,.032,.105),vec3(.016,.096,.075),smoothstep(-.3,.3,q.x)) * (.09 + .69 * strip);',
            'float d = distance(facetWorld, cursorWorld) / glowScale;',
            'outgoingLight += vec3(.42,.37,.62) * .16 * exp(-1.6*d*d) * glowAmount;',
            '#include <opaque_fragment>',
          ].join('\n'),
        );
  };
  return material;
}

// Project the print coordinates onto the actual four corners of a shard's
// plane. CSS and the canvas then use identical perspective, even while tipped.
function transformPlane(piece, stage) {
  const { face, px, py, page, surface } = piece;
  const { w, h } = page;
  const {
    vector: v,
    camera,
    layout: { width, height },
  } = stage;
  const project = (x, y) => {
    v.set(x - px, py - y, 0)
      .applyMatrix4(face.matrixWorld)
      .project(camera);
    return [((v.x + 1) * width) / 2, ((1 - v.y) * height) / 2];
  };
  const [x0, y0] = project(0, 0),
    [x1, y1] = project(w, 0);
  const [x2, y2] = project(w, h),
    [x3, y3] = project(0, h);
  const corners = [x0, y0, x1, y1, x2, y2, x3, y3, w, h];
  // Floating point jitter in the moving centroids shouldn't retarget a link.
  if (piece.projection && corners.every((x, i) => Math.abs(x - piece.projection[i]) < 0.32)) return;
  const dx1 = x1 - x2,
    dx2 = x3 - x2,
    dx3 = x0 - x1 + x2 - x3;
  const dy1 = y1 - y2,
    dy2 = y3 - y2,
    dy3 = y0 - y1 + y2 - y3;
  const det = dx1 * dy2 - dx2 * dy1;
  if (!Number.isFinite(det) || Math.abs(det) < 0.001) return;
  const g = (dx3 * dy2 - dx2 * dy3) / det;
  const j = (dx1 * dy3 - dx3 * dy1) / det;
  const m = [
    (x1 - x0 + g * x1) / w,
    (y1 - y0 + g * y1) / w,
    0,
    g / w,
    (x3 - x0 + j * x3) / h,
    (y3 - y0 + j * y3) / h,
    0,
    j / h,
    0,
    0,
    1,
    0,
    x0,
    y0,
    0,
    1,
  ];
  surface.style.transform = 'matrix3d(' + m.join(',') + ')';
  piece.projection = corners;
}

function spring(state, target, dt) {
  const steps = Math.max(1, Math.ceil(dt / 0.01));
  const h = dt / steps;
  for (let i = 0; i < steps; i++) {
    state.velocity += (170 * (target - state.x) - 19 * state.velocity) * h;
    state.x += state.velocity * h;
  }
  return state.x;
}

class Shard {
  constructor(stage, index, page, surface) {
    const { T } = stage;
    this.stage = stage;
    this.index = index;
    this.page = page;
    this.surface = surface;
    this.nav = index === 0;
    this.sliver = index === -1;
    this.group = new T.Group();
    this.glass = new T.Mesh(new T.BufferGeometry(), makeGlass(stage, this.sliver));
    this.glass.userData.piece = this;
    this.face = new T.Mesh(new T.BufferGeometry(), page.ink);
    this.face.position.z = 0.28;
    this.group.add(this.glass, this.face);
    (this.sliver ? stage.scene : stage.block).add(this.group);
    this.lift = { x: 0, velocity: 0 };
    this.rx = { x: 0, velocity: 0 };
    this.ry = { x: 0, velocity: 0 };
    this.spin = new T.Vector3(
      Math.random() * 2 - 1,
      Math.random() * 2 - 1,
      Math.random() - 0.5,
    ).normalize();
    this.tumble = 2 + Math.random() * 1.6;
    this.forward = 420 + Math.random() * 380;
    this.outward = 0.68 + Math.random() * 0.38;
    this.drop = 0.22 + Math.random() * 0.23;
  }
  cut(points, scale, insetBy, radius = 20 * scale) {
    const { T } = this.stage;
    const depth = (this.sliver ? 11 : 13) * scale;
    const bevel = 2.6 * scale;
    const polygon = inset(points, insetBy + bevel);
    const xs = polygon.map(([x]) => x),
      ys = polygon.map(([, y]) => y);
    this.width = Math.max(...xs) - Math.min(...xs);
    this.height = Math.max(...ys) - Math.min(...ys);
    this.px = Math.min(...xs) + this.width * 0.5;
    this.py = Math.min(...ys) + this.height * 0.5;
    const shape = rounded(T, polygon, this.px, this.py, radius);
    const glass = new T.ExtrudeGeometry(shape, {
      curveSegments: 5,
      depth,
      steps: 1,
      bevelSegments: 3,
      bevelSize: bevel,
      bevelThickness: bevel,
      bevelEnabled: true,
    });
    glass.translate(0, 0, -depth - bevel);
    const ink = new T.ShapeGeometry(shape, 5);
    const { position, uv } = ink.attributes;
    for (let n = 0; n < position.count; n++) {
      uv.setXY(
        n,
        (this.px + position.getX(n)) / this.page.w,
        1 - (this.py - position.getY(n)) / this.page.h,
      );
    }
    this.glass.geometry.dispose();
    this.face.geometry.dispose();
    this.glass.geometry = glass;
    this.face.geometry = ink;
  }
  reset() {
    for (const s of [this.lift, this.rx, this.ry]) s.x = s.velocity = 0;
  }
  pose(dt, flight) {
    const { layout: l, hover, localHit } = this.stage;
    const active = hover === this && !flight;
    const p = spring(this.lift, active ? 1 : 0, dt);
    const maxAngle = this.sliver ? 0.14 : 0.24;
    const x = clamp((-2 * localHit.y) / this.height, -1, 1);
    const y = clamp((2 * localHit.x) / this.width, -1, 1);
    const rx = spring(this.rx, active ? x * maxAngle : 0, dt);
    const ry = spring(this.ry, active ? y * maxAngle : 0, dt);
    const material = this.glass.material;
    material.envMapIntensity = 1 + 0.9 * clamp(p);
    if (!this.sliver) material.iridescence = 0.55 + 0.45 * clamp(p);
    const node = this.group;
    const bx = this.page.left + this.px,
      by = this.page.top - this.py;
    if (this.sliver) {
      const t = this.stage.elapsed;
      node.rotation.set(0.08 + 0.03 * Math.sin(t * 4.8) + rx, -0.16 + 0.04 * Math.cos(t * 5.5) + ry, 0);
      node.position.set(bx, by, p * 8);
      return;
    }
    const direction = this.nav ? -1 : Math.sign(bx || 1);
    node.position.set(
      bx + direction * this.outward * l.width * flight,
      by - l.height * (this.drop * flight + 0.86 * flight * flight),
      l.s * (this.forward * flight + (this.nav ? 32 : 50) * p),
    );
    node.rotation.set(rx, ry, 0);
    if (flight) node.rotateOnAxis(this.spin, flight * this.tumble);
  }
  dispose() {
    this.group.removeFromParent();
    this.glass.geometry.dispose();
    this.face.geometry.dispose();
    this.glass.material.dispose();
  }
}

function arrow(c, x, y, size, diagonal = true) {
  c.save();
  c.translate(x, y);
  if (diagonal) c.rotate(-PI / 4);
  c.beginPath();
  c.moveTo(-size / 2, 0);
  c.lineTo(size / 2, 0);
  c.moveTo(size * 0.13, -size * 0.37);
  c.lineTo(size / 2, 0);
  c.lineTo(size * 0.13, size * 0.37);
  c.lineWidth = Math.max(1.25, size * 0.083);
  c.strokeStyle = c.fillStyle;
  c.stroke();
  c.restore();
}

// A non-quantitative engraving. The loops continue across three cuts and
// refract when the pieces separate. They are not a chart or a price series.
function engraving(c, l) {
  const { pw: w, ph: h, portrait } = l;
  c.save();
  const r = portrait ? Math.min(w * 0.149, h * 0.082) : Math.min(w * 0.13, h * 0.196);
  c.translate(w * (portrait ? 0.455 : 0.591), h * (portrait ? 0.51 : 0.493));
  c.rotate(portrait ? 0.66 : -0.46);
  const gradient = c.createLinearGradient(-r * 0.95, -r * 0.7, r, r * 0.8);
  gradient.addColorStop(0, '#97eddd');
  gradient.addColorStop(0.34, '#dfdcff');
  gradient.addColorStop(0.62, '#ac97ff');
  gradient.addColorStop(1, '#d3f9f1');
  c.strokeStyle = gradient;
  c.lineWidth = portrait ? 0.72 : 0.87;
  const count = portrait ? 40 : 80;
  for (let j = 0; j < count; j++) {
    const a = (j * TAU) / count;
    c.globalAlpha = 0.155 + (0.17 * (Math.cos(a * 3) + 1)) / 2;
    c.beginPath();
    c.ellipse(
      r * Math.cos(a) * 0.77,
      r * Math.sin(a) * 0.453,
      r * (0.493 + 0.082 * Math.sin(3 * a)),
      r * 0.307,
      a + 0.49 * Math.sin(a * 2),
      0,
      TAU,
    );
    c.stroke();
  }
  c.restore();
}

class Print {
  constructor(T, dpr) {
    this.canvas = document.createElement('canvas');
    this.ctx = this.canvas.getContext('2d', { alpha: true });
    this.texture = new T.CanvasTexture(this.canvas);
    this.texture.colorSpace = T.SRGBColorSpace;
    this.texture.anisotropy = 4;
    this.ink = new T.MeshBasicMaterial({
      transparent: true,
      map: this.texture,
      depthWrite: false,
      toneMapped: false,
    });
    this.dpr = dpr;
  }
  resize(w, h, left, top, limit) {
    Object.assign(this, { w, h, left, top });
    const factor = Math.min(this.dpr, limit / w, limit / h);
    const width = Math.ceil(w * factor),
      height = Math.ceil(h * factor);
    // WebGL2 allocates immutable texture storage on the first upload.
    if (width !== this.canvas.width || height !== this.canvas.height) {
      this.texture.dispose();
      this.canvas.width = width;
      this.canvas.height = height;
    }
    this.ctx.setTransform(this.canvas.width / w, 0, 0, this.canvas.height / h, 0, 0);
  }
  clear(rebuild) {
    this.ctx.clearRect(0, 0, this.w, this.h);
    this.rebuild = rebuild;
  }
  start(piece) {
    this.node = piece.surface;
    if (this.rebuild) {
      this.node.replaceChildren();
      Object.assign(this.node.style, { width: this.w + 'px', height: this.h + 'px' });
    }
  }
  link(key, id, x, y, w, h, label) {
    if (!this.rebuild) return null;
    const a = control(key, 'facet-link');
    a.dataset.facetPart = id;
    a.setAttribute('aria-label', label);
    Object.assign(a.style, { left: x + 'px', top: y + 'px', width: w + 'px', height: h + 'px' });
    this.node.append(a);
    return { a, x, y };
  }
  text(
    str,
    x,
    y,
    size,
    color,
    { weight = 450, tracking = 0, max = Infinity, link, tag = 'span', align = 'left' } = {},
  ) {
    if (!str) return 0;
    const c = this.ctx;
    c.font = weight + ' ' + size + 'px ' + FONT;
    c.letterSpacing = size * tracking + 'px';
    c.textBaseline = 'middle';
    c.textAlign = 'left';
    c.fillStyle = color;
    let width = c.measureText(str).width;
    if (width > max) {
      size *= max / width;
      c.font = weight + ' ' + size + 'px ' + FONT;
      c.letterSpacing = size * tracking + 'px';
      width = c.measureText(str).width;
    }
    if (align === 'right') x -= width;
    else if (align === 'center') x -= width / 2;
    c.fillText(str, x, y);
    if (this.rebuild) {
      const span = el(tag, 'facet-text', str);
      Object.assign(span.style, {
        left: x - (link?.x || 0) + 'px',
        top: y - size / 2 - (link?.y || 0) + 'px',
        fontSize: size + 'px',
        fontWeight: String(weight),
        letterSpacing: tracking + 'em',
      });
      (link?.a || this.node).append(span);
    }
    return width;
  }
  finish() {
    this.texture.needsUpdate = true;
  }
  dispose() {
    this.texture.dispose();
    this.ink.dispose();
  }
}

function drawNav(stage, rebuild) {
  const {
    pages: { nav: p },
    pieces,
    hot,
    layout: { s },
  } = stage;
  const { w, h, ctx: c } = p;
  p.clear(rebuild);
  p.start(pieces[0]);
  const tight = w < 645,
    tiny = w < 405,
    fold = w < 280;
  const x = fold ? 10 : tight ? Math.max(13, w * 0.043) : 0.043 * w;
  const y = 0.5 * h;
  const logo = tiny ? 22 : clamp(42 * s, 25, h * 0.55);
  c.save();
  c.translate(x, y - logo / 2);
  c.scale(logo / 32, logo / 32);
  c.fillStyle = '#f1f1f6';
  for (const [d, opacity] of MARK) {
    c.globalAlpha = opacity;
    c.fill(new Path2D(d));
  }
  c.restore();
  const name = p.text('棱镜', x + logo * 1.29, y, tiny ? 16 : Math.max(18, 28 * s), '#efeff3', {
    weight: 600,
    tracking: 0.025,
  });
  const size = fold ? 10 : tight ? clamp(w * 0.034, 11, 14) : Math.max(14, 19.5 * s);
  const ai = size * (tiny ? 3.3 : 4.8);
  const navX = tight ? w - x - ai - (fold ? 5.2 : tiny ? 5.7 : 6.55) * size : w * 0.49;
  const pitch = tight ? (fold ? 4.6 : tiny ? 5.1 : 5.8) * size : Math.max(92, w * 0.097);
  const brandEnd = x + logo * 1.29 + name;
  const wide = w >= 810;
  const available = navX - pitch * (wide ? 1.5 : 1) - size * 2 - brandEnd;
  if (available > 55)
    p.text(
      'FACET',
      brandEnd + (tight ? 8 : Math.max(10, 15 * s)),
      y + 1,
      tight ? 9 : Math.max(10, 14 * s),
      '#c2c2cb',
      { weight: 550, tracking: 0.18, max: available - 20 },
    );
  NAV.forEach(([key, label], i) => {
    if ((tight && i === 0) || (!wide && key === 'sources')) return;
    const id = 'nav-' + key;
    const main = key === 'ai';
    const lx = main ? w - x - ai : navX + (i - (wide ? 1.5 : tight ? 2 : 1)) * pitch - size * 2;
    const ww = main ? ai : size * 4;
    const pad = fold ? 3 : 6;
    const link = p.link(key, id, lx - pad, y - 20, ww + 2 * pad, 40, label);
    const width = p.text(label, lx, y, size, hot === id ? '#fff' : main ? '#efeff4' : '#bfbfc8', {
      weight: 500,
      link,
    });
    if (main && !tiny) arrow(c, lx + width + size, y, size);
  });
  p.finish();
}

function drawLead(stage) {
  const {
    items,
    pages: { panel: p },
    pieces,
    layout: l,
    hot,
  } = stage;
  const item = items[0];
  const { w, h, ctx: c } = p;
  const mobile = l.portrait;
  const s = l.s,
    x = (mobile ? 0.061 : 0.046) * w;
  const unit = Math.min(w, h);
  const titleSize = mobile ? Math.min(w * 0.123, h * 0.066) : Math.min(w * 0.078, h * 0.197);
  const narrow = !mobile && w < 990;
  const titleY = h * (mobile ? 0.085 : narrow ? 0.332 : 0.307);
  const subY = h * (mobile ? 0.143 : 0.479);
  const subSize = mobile
    ? Math.min(w * 0.059, h * 0.04)
    : Math.min(w * (item.value ? 0.047 : 0.032), h * 0.092);
  const eyebrow = mobile ? clamp(unit * 0.024, 8, 12) : Math.max(10, s * 13.5);
  const titleInk = c.createLinearGradient(0, titleY - titleSize * 0.5, 0, titleY + titleSize * 0.5);
  titleInk.addColorStop(0, '#e7e7ea');
  titleInk.addColorStop(1, '#bdbdc3');
  p.start(pieces[1]);
  p.text('A-SHARE MARKET', x, h * (mobile ? 0.032 : 0.135), eyebrow, '#acacb8', {
    weight: 500,
    tracking: 0.2,
    max: w * (mobile ? 0.46 : 0.137),
  });
  const link = p.link(
    'overview',
    'headline',
    x,
    titleY - 0.5 * titleSize,
    titleSize * 3.83,
    titleSize,
    item.label + '，' + (item.value || missing),
  );
  p.text(item.label, x - titleSize * 0.039, titleY, titleSize, titleInk, {
    weight: 500,
    tracking: -0.045,
    tag: 'h1',
    link,
  });
  const infoY = h * (mobile ? 0.181 : 0.569);
  const infoSize = mobile ? clamp(w * 0.034, 11, 16) : clamp(24 * s, 11, w * 0.016);
  const hasQuote = hasValue(item.price) && item.benchmark;
  const highlightPrice = hasQuote && !item.value;
  if (!highlightPrice) {
    const value = item.value || missing;
    const tw = p.text(value, x, subY, subSize, item.value ? '#e4e3ef' : '#c3c2cd', {
      weight: 450,
      tracking: -0.026,
      max: w * (mobile ? 0.38 : 0.16),
    });
    const labelSize = mobile ? clamp(w * 0.031, 10, 14) : Math.min(h * 0.045, Math.max(12, s * 19));
    if (item.value)
      p.text('综合分', x + tw + labelSize * 0.78, subY + subSize * 0.12, labelSize, '#b8b7c4');
  } else {
    p.text(item.caption || '综合分暂缺，等待样本', x, infoY, infoSize, '#b7b6c1', { max: w * (mobile ? 0.5 : 0.22) });
  }
  if (hasQuote) {
    const y = highlightPrice ? subY : infoY;
    const priceSize = highlightPrice ? Math.min(mobile ? w * 0.052 : w * 0.03, h * 0.069) : infoSize * 1.08;
    let start = x;
    start += p.text(item.benchmark, start, y, infoSize, '#cccbd5', { max: w * (mobile ? 0.145 : 0.058) });
    start += infoSize * 0.56;
    start += p.text(item.price, start, y, priceSize, '#e3e2ea', {
      max: w * (mobile ? 0.208 : 0.105),
      weight: 500,
      tracking: -0.027,
    });
    if (hasValue(item.change)) {
      const col = /^[−-]/.test(item.change)
        ? '#73dbb4'
        : item.change.startsWith('+')
          ? '#ffa09a'
          : '#cccbd5';
      p.text(item.change, start + infoSize * 0.55, y, infoSize, col, {
        weight: 500,
        max: w * (mobile ? 0.139 : 0.05),
      });
    }
  } else p.text(summary(item), x, infoY, infoSize, '#bababf', { max: w * (mobile ? 0.58 : 0.27) });

  const btnSize = mobile ? clamp(w * 0.034, 11, 16) : clamp(20 * s, Math.min(14, w * 0.019), h * 0.043);
  const bw = Math.min(btnSize * 7.55, w * (mobile ? 0.307 : 0.134));
  const bh = Math.min(btnSize * 2.97, h * (mobile ? 0.067 : 0.103));
  const bx = mobile ? w * 0.648 : x;
  const by = h * (mobile ? 0.099 : 0.716);
  const hitHeight = Math.max(38, bh);
  const cta = p.link('overview', 'cta', bx, by - hitHeight / 2, bw, hitHeight, '查看总览');
  c.fillStyle = hot === 'cta' ? '#36d67e' : '#e6e6ec';
  c.beginPath();
  c.roundRect(bx, by - bh / 2, bw, bh, Math.min(6, 0.18 * bh));
  c.fill();
  p.text('查看总览', bx + bw * 0.143, by, btnSize, '#121217', { weight: 550, link: cta, max: bw * 0.56 });
  arrow(c, bx + bw * 0.812, by, btnSize * 1.08);
  const termX = mobile ? bx + (bw - 5.8 * btnSize) / 2 : bx + bw + btnSize * 2;
  const termY = mobile ? h * 0.182 : by;
  const term = p.link(
    'terms',
    'terms',
    termX - 4,
    termY - hitHeight / 2,
    btnSize * 6.4,
    hitHeight,
    '指标释义',
  );
  p.text('指标释义', termX, termY, btnSize, hot === 'terms' ? '#fff' : '#d0cfd8', { link: term });
  arrow(c, termX + btnSize * 5.21, termY, btnSize * 1.19, false);
  if (hot === 'terms') c.fillRect(termX, termY + btnSize * 0.82, 5.86 * btnSize, 1);
  if (!mobile) p.text('© 棱镜  FACET', x, h * 0.936, Math.max(11, 14 * s), '#9797a3', { tracking: 0.045 });
}

function drawMetrics(stage) {
  const {
    items,
    pages: { panel: p },
    pieces,
    layout: { portrait, s },
    hot,
  } = stage;
  const { w, h, ctx: c } = p;
  const narrow = !portrait && w < 990;
  const positions = portrait
    ? [
        [0.061, 0.345, 0.308],
        [0.061, 0.587, 0.305],
        [0.681, 0.563, 0.272],
        [0.061, 0.898, 0.42],
      ]
    : [
        narrow ? [0.326, 0.083, 0.127] : [0.36, 0.103, 0.096],
        narrow ? [0.57, 0.083, 0.14] : [0.589, 0.103, 0.14],
        [0.497, 0.758, 0.211],
        [0.822, 0.406, 0.141],
      ];
  for (let i = 0; i < 4; i++) {
    const item = items[i + 1],
      key = item.key;
    const [u, v, dw] = positions[i];
    const x = w * u,
      y = h * v,
      max = w * dw;
    const last = portrait && i === 3;
    const label = portrait ? clamp(w * 0.041, 13, 20) : clamp(27 * s, 14, h * 0.053);
    const val = portrait ? clamp(w * 0.075, 22, h * 0.048) : Math.min(65 * s, h * 0.09);
    const sub = portrait ? clamp(w * 0.0295, 10.5, 14) : Math.min(Math.max(13, 18.5 * s), h * 0.041);
    const vy = y + (last ? 0 : portrait ? 0.05 : narrow && i < 2 ? 0.074 : 0.084) * h;
    const sy = y + (last ? 0.05 : portrait ? 0.092 : narrow && i < 2 ? 0.141 : 0.161) * h;
    const caption = item.caption || (item.value ? item.asof : missing);
    p.start(pieces[i + 2]);
    const link = p.link(
      key,
      key,
      x - 5,
      y - label,
      (last ? w * 0.845 : max) + 10,
      sy - y + label + sub,
      [item.label, item.value, caption].filter(Boolean).join('，'),
    );
    const compactTitle = portrait && w < 330 && i === 2;
    const title = compactTitle ? item.label.replace(/\s/g, '') : item.label;
    const width = p.text(title, x, y, label, hot === key ? '#fff' : '#e5e5ed', {
      weight: 500,
      link,
      max: compactTitle ? max : max - 1.45 * label,
      tag: 'h2',
    });
    c.fillStyle = hot === key ? '#c7bfff' : '#aaa9b4';
    if (!compactTitle) arrow(c, x + width + label * 0.84, y, label * 0.88);
    const hasWords = /[\u3400-\u9fff]/.test(item.value);
    p.text(
      item.value || '—',
      last ? w * 0.562 : x,
      vy,
      hasWords ? val * 0.74 : val,
      item.value ? '#e1e0ea' : '#a3a3b0',
      { tracking: hasWords ? -0.018 : -0.042, weight: 450, link, max },
    );
    p.text(caption, last ? w * 0.562 : x, sy, sub, '#b1b1bd', { link, max });
  }
  const date = dateLabel(items);
  if (date) {
    p.text(
      date,
      portrait ? w * 0.061 : w * 0.967,
      h * (portrait ? 0.95 : 0.936),
      portrait ? 10 : Math.max(11, 14 * s),
      '#9999a7',
      { align: portrait ? 'left' : 'right', tracking: 0.075, max: w * (portrait ? 0.31 : 0.061) },
    );
  }
}

function drawPaper(stage, rebuild = false) {
  const { panel } = stage.pages;
  panel.clear(rebuild);
  engraving(panel.ctx, stage.layout);
  drawLead(stage);
  drawMetrics(stage);
  panel.finish();
}

const outBack = (v) => 1 + 1.56 * (v - 1) ** 3 + 0.56 * (v - 1) ** 2;
const span = (n, min, duration) => clamp((n - min) / duration);

class GlassStage {
  constructor(options) {
    Object.assign(this, options);
    const { T, RoomEnvironment, root, plane, canvas, context, back } = options;
    this.renderer = new T.WebGLRenderer({ canvas, context, antialias: true, alpha: true });
    this.renderer.debug.onShaderError = (gl, program, vertex, fragment) => {
      throw new Error(
        gl.getProgramInfoLog(program) || gl.getShaderInfoLog(fragment) || gl.getShaderInfoLog(vertex),
      );
    };
    // Reveal the definitions behind the flying glass. The root supplies
    // the solid background, which remains visible between all five shards.
    this.renderer.setClearColor(0x050507, 0);
    this.renderer.toneMapping = T.ACESFilmicToneMapping;
    this.renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
    this.scene = new T.Scene();
    this.block = new T.Group();
    this.scene.add(this.block);
    this.camera = new T.PerspectiveCamera(30);
    this.vector = new T.Vector3();
    this.localHit = new T.Vector3();
    this.pointer = new T.Vector2();
    this.ray = new T.Raycaster();
    this.elapsed = this.last = this.lastRebuild = 0;
    this.glow = {
      point: { value: new T.Vector3() },
      scale: { value: 300 },
      amount: { value: 0 },
    };
    this.cursor = { inside: false, u: 0.5, v: 0.5, x: 0, y: 0 };
    this.hover = this.hot = null;
    this.phase = 'enter';
    this.running = false;
    const pmrem = new T.PMREMGenerator(this.renderer);
    const room = new RoomEnvironment();
    this.environment = pmrem.fromScene(room, 0.04);
    room.dispose();
    pmrem.dispose();
    this.scene.environment = this.environment.texture;
    this.scene.environmentIntensity = 0.42;
    const light = new T.DirectionalLight(0xe9efff, 1.35);
    light.position.set(-3, 4, 5);
    this.scene.add(light);
    this.pages = { nav: new Print(T, 2), panel: new Print(T, 2), sliver: new Print(T, 2) };
    this.pieces = Array.from({ length: 6 }, (_, i) => {
      const surface = el(i === 0 ? 'nav' : 'div', 'facet-surface');
      if (i === 0) surface.setAttribute('aria-label', '主要导航');
      plane.append(surface);
      return new Shard(this, i, i ? this.pages.panel : this.pages.nav, surface);
    });
    this.sliver = new Shard(this, -1, this.pages.sliver, back);
    this.sliver.group.visible = false;
    this.hits = this.pieces.map(({ glass }) => glass);
    this.tick = this.tick.bind(this);
    this.resizeObserver = new ResizeObserver(() => {
      if (!this.running) return;
      try {
        this.resize();
      } catch (error) {
        this.fail(error);
      }
    });
    this.canvasLoss = (event) => {
      event.preventDefault();
      this.fail();
    };
    this.canvas.addEventListener('webglcontextlost', this.canvasLoss);
    root.prepend(canvas);
    Promise.all([400, 500, 600, 650].map((n) => document.fonts.load(n + ' 18px "Facet Inter"')))
      .then(() => {
        if (this.running) this.print(true);
      })
      .catch(() => {});
  }
  get leaving() {
    return this.phase === 'leave';
  }
  resume(definitions) {
    if (this.running) return;
    this.running = true;
    this.listeners = new AbortController();
    const opts = { signal: this.listeners.signal, passive: true };
    this.root.addEventListener(
      'pointermove',
      (event) => {
        if (event.pointerType === 'touch') return;
        this.locate(event);
        const part = event.target.closest('[data-facet-part]')?.dataset.facetPart || null;
        this.setHot(part);
      },
      opts,
    );
    this.root.addEventListener('pointerleave', () => this.resetPointer(), opts);
    window.addEventListener('blur', () => this.resetPointer(), opts);
    document.addEventListener(
      'visibilitychange',
      () => {
        if (document.hidden) {
          cancelAnimationFrame(this.frame);
          this.resetPointer();
        } else {
          this.last = 0;
          this.frame = requestAnimationFrame(this.tick);
        }
      },
      opts,
    );
    this.resizeObserver.observe(this.root);
    this.phase = definitions ? 'terms' : 'enter';
    this.phaseStart = null;
    this.block.rotation.set(0.8 * DEG, -1.2 * DEG, 0);
    this.sliver.group.visible = definitions;
    for (const piece of [...this.pieces, this.sliver]) piece.reset();
    this.resize(true);
    this.last = 0;
    this.frame = requestAnimationFrame(this.tick);
  }
  pause() {
    this.running = false;
    this.listeners?.abort();
    this.resizeObserver.disconnect();
    cancelAnimationFrame(this.frame);
    this.clearFlight();
    this.resetPointer();
    this.glow.amount.value = 0;
  }
  clearFlight() {
    this.after = null;
    this.root.style.cursor = '';
    this.plane.style.visibility = '';
  }
  dispose() {
    this.pause();
    this.canvas.removeEventListener('webglcontextlost', this.canvasLoss);
    for (const piece of [...this.pieces, this.sliver]) piece.dispose();
    Object.values(this.pages).forEach((page) => page.dispose());
    this.environment.dispose();
    this.renderer.dispose();
    if (!this.context.isContextLost()) this.renderer.forceContextLoss();
    this.canvas.remove();
    this.back.removeAttribute('style');
  }
  setItems(items) {
    this.items = items;
    if (this.running && this.layout) this.print(true);
  }
  setHot(part) {
    if (part === this.hot) return;
    const before = this.hot;
    this.hot = part;
    if (!this.running || !this.layout) return;
    if ([before, part].some((key) => key?.startsWith('nav-'))) drawNav(this, false);
    if ([before, part].some((key) => key && key !== 'headline' && !key.startsWith('nav-'))) drawPaper(this);
  }
  print(rebuild) {
    if (!this.layout) return;
    const focused = this.plane.contains(document.activeElement)
      ? document.activeElement.dataset.facetPart
      : null;
    drawNav(this, rebuild);
    drawPaper(this, rebuild);
    this.printSliver();
    if (rebuild && focused) {
      const target = [...this.plane.querySelectorAll('[data-facet-part]')].find(
        (el) => el.dataset.facetPart === focused,
      );
      target?.focus({ preventScroll: true });
    }
  }
  printSliver() {
    const p = this.pages.sliver;
    p.clear(false);
    const size = clamp(this.layout.width * 0.0084, 13, p.w * 0.115);
    p.text('← 返回', p.w * 0.516, p.h * 0.634, size, this.hover?.sliver ? '#b9abff' : '#ffffff', {
      weight: 500,
      align: 'center',
    });
    p.finish();
  }
  resize(force = false) {
    const { width, height } = this.root.getBoundingClientRect();
    if (width < 1 || height < 1) {
      this.layout = null;
      return;
    }
    if (!force && width === this.layout?.width && height === this.layout?.height) return;
    const phone = width <= 650 || height < 500;
    const portrait = width < height;
    const pw = phone ? width - 32 : width * 0.89;
    const blockHeight = phone ? height - 32 : height * 0.83;
    const navHeight = blockHeight * 0.108;
    const ph = blockHeight - navHeight - 14;
    const s = pw / 1730;
    const top = blockHeight / 2;
    const distance = height / (2 * Math.tan(15 * DEG));
    this.layout = { width, height, pw, ph, blockHeight, navHeight, s, portrait, top };
    this.renderer.setSize(width, height, false);
    this.camera.aspect = width / height;
    this.camera.near = distance / 250;
    this.camera.far = distance + 5000;
    this.camera.position.set(0, 0, distance);
    this.camera.updateProjectionMatrix();
    this.camera.updateMatrixWorld(true);
    this.glow.scale.value = 300 * s;
    const limit = this.renderer.capabilities.maxTextureSize;
    this.pages.nav.resize(pw, navHeight, -pw / 2, top, limit);
    this.pages.panel.resize(pw, ph, -pw / 2, top - navHeight - 14, limit);
    this.pieces[0].cut(
      [
        [0, 0],
        [pw, 0],
        [pw, navHeight],
        [0, navHeight],
      ],
      s,
      0,
    );
    this.recut();
    const compact = width <= 850 || height <= 650;
    const sw = compact ? 157 : width * 0.14;
    const sh = compact ? Math.min(76, height * 0.174) : height * 0.108;
    const sx = compact ? Math.max(18, (width - 550) / 2 + 20) : width * 0.147;
    const sy = compact ? Math.min(height * 0.043, 36) : height * 0.169;
    this.pages.sliver.resize(sw, sh, sx - width / 2, height / 2 - sy, limit);
    const k = sw / (1918 * 0.14);
    this.sliver.cut(
      [
        [0, (sh * 74) / 108],
        [sw * 0.75, 0],
        [sw, sh],
        [(sw * 4) / 140, (sh * 89) / 108],
      ],
      k,
      0,
      13 * k,
    );
    Object.assign(this.back.style, {
      width: sw + 'px',
      height: sh + 'px',
      fontSize: Math.max(13, width * 0.0084) + 'px',
      clipPath: 'polygon(0 68.52%, 75% 0, 100% 100%, 2.86% 82.41%)',
    });
    this.print(true);
  }
  recut() {
    const l = this.layout;
    const polygons = cells(l, this.elapsed, this.cursor, this.glow.amount.value);
    for (let i = 0; i < 5; i++) this.pieces[i + 1].cut(polygons[i], l.s, 7 * l.s);
  }
  locate(event) {
    if (!this.layout) return;
    this.pointerTime = performance.now();
    const { left, top } = this.root.getBoundingClientRect();
    const { width, height, navHeight, blockHeight, pw, ph } = this.layout;
    const x = event.clientX - left,
      y = event.clientY - top;
    this.pointer.set((x / width) * 2 - 1, 1 - (y / height) * 2);
    Object.assign(this.cursor, {
      inside: true,
      x: this.pointer.x,
      y: -this.pointer.y,
      u: 0.5 + (x - width / 2) / pw,
      v: (y - (height - blockHeight) / 2 - navHeight - 14) / ph,
    });
    this.glow.point.value.set(x - width / 2, height / 2 - y, 0);
  }
  resetPointer() {
    this.pointerTime = performance.now();
    this.cursor.inside = false;
    this.cursor.x = this.cursor.y = 0;
    this.setHot(null);
    this.hover = null;
    this.root.style.cursor = '';
  }
  cast() {
    if (!this.cursor.inside || !this.layout) return null;
    this.ray.setFromCamera(this.pointer, this.camera);
    const list = this.phase === 'terms' ? [this.sliver.glass] : this.hits;
    const picked = this.ray.intersectObjects(list, false)[0];
    if (!picked) return null;
    const piece = picked.object.userData.piece;
    this.localHit.copy(picked.point);
    piece.group.worldToLocal(this.localHit);
    return piece;
  }
  pick(event) {
    if (this.leaving || !this.layout) return;
    if (event.target !== this.canvas && !event.target.closest('.facet-surface')) return;
    this.locate(event);
    const piece = this.cast();
    if (event.pointerType === 'touch') this.resetPointer();
    if (piece?.sliver) return 'back';
    if (piece && !piece.nav) return this.items[piece.index - 1].key;
  }
  depart(callback) {
    this.phase = 'leave';
    this.phaseStart = performance.now();
    this.after = callback;
    this.plane.style.visibility = 'hidden';
    this.resetPointer();
    if (!callback) this.printSliver();
  }
  returnHome() {
    this.phase = 'return';
    this.phaseStart = performance.now();
    this.after = null;
    this.plane.style.visibility = '';
    this.resetPointer();
  }
  tick(now) {
    if (!this.running || document.hidden) return;
    try {
      if (this.layout) this.paint(now);
    } catch (error) {
      this.fail(error);
      return;
    }
    if (this.running) this.frame = requestAnimationFrame(this.tick);
  }
  paint(now) {
    this.phaseStart ??= now;
    const t = Math.max(0, now - this.phaseStart) / 1000;
    // When only the slow drift changes, render at its update rate. Pointer
    // motion, settling springs and transitions retain the full refresh rate.
    if (this.phase === 'home' && now - (this.pointerTime || 0) > 1250 && now - this.lastRebuild < 1000 / 45)
      return;
    const dt = this.last ? clamp((now - this.last) / 1000, 0, 0.06) : 1 / 60;
    this.elapsed += dt;
    this.last = now;
    if (t >= 0.87 && this.phase !== 'home' && this.phase !== 'terms') {
      if (this.leaving && this.after) {
        const finish = this.after;
        this.clearFlight();
        finish();
        return;
      }
      this.phase = this.leaving ? 'terms' : 'home';
      this.plane.style.visibility = '';
    }
    const rest = this.phase === 'home' || this.phase === 'terms';
    const prev = this.hover;
    this.hover = rest ? this.cast() : null;
    const { block, cursor, glow, phase, sliver } = this;
    if (prev !== this.hover) {
      this.root.style.cursor = this.hover && !this.hover.nav ? 'pointer' : '';
      if (prev?.sliver || this.hover?.sliver) this.printSliver();
    }
    const easing = 1 - Math.exp(-dt / 0.3);
    block.rotation.y += ((cursor.x * 7 - 1.2) * DEG - block.rotation.y) * easing;
    block.rotation.x += ((-cursor.y * 5.5 + 0.8) * DEG - block.rotation.x) * easing;
    glow.amount.value += ((cursor.inside ? 1 : 0) - glow.amount.value) * (1 - Math.exp(-dt / 0.166));
    block.visible = phase !== 'terms';
    if (block.visible) {
      if (!this.leaving && now - this.lastRebuild >= 1000 / 45) {
        this.recut();
        this.lastRebuild = now - ((now - this.lastRebuild) % (1000 / 45));
      }
      this.pieces.forEach((piece, i) => {
        const v = span(t, i * 0.03, 0.72);
        const f = phase === 'home' ? 0 : this.leaving ? v ** 3 : 1 - outBack(v);
        piece.pose(dt, f);
      });
    }
    const factor =
      phase === 'terms'
        ? 1
        : this.leaving && !this.after
          ? outBack(span(t, 0.3, 0.42))
          : phase === 'return'
            ? 1 - span(t, 0, 0.25) ** 2
            : 0;
    sliver.group.visible = factor > 0;
    if (factor > 0) {
      sliver.group.scale.setScalar(factor);
      sliver.pose(dt, 0);
    }
    this.renderer.render(this.scene, this.camera);
    if (block.visible && !this.leaving) {
      for (const p of this.pieces) transformPlane(p, this);
    }
    if (factor > 0) transformPlane(sliver, this);
  }
}
