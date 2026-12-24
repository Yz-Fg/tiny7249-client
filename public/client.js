'use strict';

/* ========================= 基础数学 (列主序 mat4) ========================= */
function mat4Identity() {
  return new Float32Array([1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1]);
}
function mat4Mul(a, b) {
  const o = new Float32Array(16);
  for (let c = 0; c < 4; c++) {
    for (let r = 0; r < 4; r++) {
      o[c * 4 + r] = a[r] * b[c * 4] + a[4 + r] * b[c * 4 + 1] +
                     a[8 + r] * b[c * 4 + 2] + a[12 + r] * b[c * 4 + 3];
    }
  }
  return o;
}
function mat4Translate(x, y, z) {
  const m = mat4Identity();
  m[12] = x; m[13] = y; m[14] = z;
  return m;
}
function mat4Scale(x, y, z) {
  const m = mat4Identity();
  m[0] = x; m[5] = y; m[10] = z;
  return m;
}
function mat4RotX(a) {
  const c = Math.cos(a), s = Math.sin(a);
  return new Float32Array([1,0,0,0, 0,c,s,0, 0,-s,c,0, 0,0,0,1]);
}
/** 角色朝向矩阵：本地 -Z 映射到 forward=(sin y,0,-cos y)，本地 +X 映射到 right=(cos y,0,sin y) */
function mat4AvatarYaw(yaw) {
  const c = Math.cos(yaw), s = Math.sin(yaw);
  return new Float32Array([c,0,s,0, 0,1,0,0, -s,0,c,0, 0,0,0,1]);
}
function mat4Perspective(fovDeg, aspect, near, far) {
  const f = 1 / Math.tan(fovDeg * Math.PI / 360);
  const nf = 1 / (near - far);
  return new Float32Array([
    f / aspect, 0, 0, 0,
    0, f, 0, 0,
    0, 0, (far + near) * nf, -1,
    0, 0, 2 * far * near * nf, 0
  ]);
}
function mat4View(eye, yaw, pitch) {
  const cy = Math.cos(yaw), sy = Math.sin(yaw);
  const cp = Math.cos(pitch), sp = Math.sin(pitch);
  const fx = sy * cp, fy = sp, fz = -cy * cp;
  const rx = cy, ry = 0, rz = sy;
  const ux = -sy * sp, uy = cp, uz = cy * sp;
  const zx = -fx, zy = -fy, zz = -fz;
  return new Float32Array([
    rx, ux, zx, 0,
    ry, uy, zy, 0,
    rz, uz, zz, 0,
    -(rx * eye[0] + ry * eye[1] + rz * eye[2]),
    -(ux * eye[0] + uy * eye[1] + uz * eye[2]),
    -(zx * eye[0] + zy * eye[1] + zz * eye[2]),
    1
  ]);
}
function mat4Invert(m) {
  const o = new Float32Array(16);
  const a00=m[0],a01=m[1],a02=m[2],a03=m[3], a10=m[4],a11=m[5],a12=m[6],a13=m[7],
        a20=m[8],a21=m[9],a22=m[10],a23=m[11], a30=m[12],a31=m[13],a32=m[14],a33=m[15];
  const b00=a00*a11-a01*a10, b01=a00*a12-a02*a10, b02=a00*a13-a03*a10,
        b03=a01*a12-a02*a11, b04=a01*a13-a03*a11, b05=a02*a13-a03*a12,
        b06=a20*a31-a21*a30, b07=a20*a32-a22*a30, b08=a20*a33-a23*a30,
        b09=a21*a32-a22*a31, b10=a21*a33-a23*a31, b11=a22*a33-a23*a32;
  let det = b00*b11 - b01*b10 + b02*b09 + b03*b08 - b04*b07 + b05*b06;
  if (!det) return mat4Identity();
  det = 1 / det;
  o[0]=(a11*b11-a12*b10+a13*b09)*det; o[1]=(a02*b10-a01*b11-a03*b09)*det;
  o[2]=(a31*b05-a32*b04+a33*b03)*det; o[3]=(a22*b04-a21*b05-a23*b03)*det;
  o[4]=(a12*b08-a10*b11-a13*b07)*det; o[5]=(a00*b11-a02*b08+a03*b07)*det;
  o[6]=(a32*b02-a30*b05-a33*b01)*det; o[7]=(a20*b05-a22*b02+a23*b01)*det;
  o[8]=(a10*b10-a11*b08+a13*b06)*det; o[9]=(a01*b08-a00*b10-a03*b06)*det;
  o[10]=(a30*b04-a31*b02+a33*b00)*det; o[11]=(a21*b02-a20*b04-a23*b00)*det;
  o[12]=(a11*b07-a10*b09-a12*b06)*det; o[13]=(a00*b09-a01*b07+a02*b06)*det;
  o[14]=(a31*b01-a30*b03-a32*b00)*det; o[15]=(a20*b03-a21*b01+a22*b00)*det;
  return o;
}

function hexToRgb(hex) {
  const h = (hex || '#ffffff').replace('#', '');
  return [
    parseInt(h.slice(0, 2), 16) / 255,
    parseInt(h.slice(2, 4), 16) / 255,
    parseInt(h.slice(4, 6), 16) / 255
  ];
}
function shade(rgb, k, add = 0) {
  return [
    Math.min(1, rgb[0] * k + add),
    Math.min(1, rgb[1] * k + add),
    Math.min(1, rgb[2] * k + add)
  ];
}

/* ========================= WebGL 场景 ========================= */
const canvas = document.getElementById('gl');
const gl = canvas.getContext('webgl', { antialias: true, alpha: false });
if (!gl) {
  document.body.innerHTML = '<div style="padding:40px;color:#fff;font-size:18px">当前浏览器不支持 WebGL，无法进入 3D 世界。</div>';
  throw new Error('WebGL unavailable');
}

function compile(type, src) {
  const sh = gl.createShader(type);
  gl.shaderSource(sh, src);
  gl.compileShader(sh);
  if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
    throw new Error(gl.getShaderInfoLog(sh));
  }
  return sh;
}
function makeProgram(vs, fs) {
  const p = gl.createProgram();
  gl.attachShader(p, compile(gl.VERTEX_SHADER, vs));
  gl.attachShader(p, compile(gl.FRAGMENT_SHADER, fs));
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) {
    throw new Error(gl.getProgramInfoLog(p));
  }
  return p;
}

const objProgram = makeProgram(`
  attribute vec3 aPos;
  attribute vec3 aNormal;
  uniform mat4 uVP;
  uniform mat4 uModel;
  varying vec3 vNormal;
  varying vec3 vWorld;
  void main() {
    vec4 w = uModel * vec4(aPos, 1.0);
    vWorld = w.xyz;
    vNormal = mat3(uModel) * aNormal;
    gl_Position = uVP * w;
  }
`, `
  precision mediump float;
  varying vec3 vNormal;
  varying vec3 vWorld;
  uniform vec3 uColor;
  uniform vec3 uEye;
  uniform vec3 uFogColor;
  uniform float uFogStart;
  uniform float uFogEnd;
  uniform int uMode;
  void main() {
    vec3 col = uColor;
    if (uMode == 1) {
      vec2 c = vWorld.xz / 2.0;
      vec2 f = abs(fract(c - 0.5) - 0.5);
      float line = 1.0 - smoothstep(0.0, 0.035, min(f.x, f.y));
      float checker = mod(floor(vWorld.x / 8.0) + floor(vWorld.z / 8.0), 2.0);
      vec3 base = mix(vec3(0.43, 0.57, 0.44), vec3(0.38, 0.52, 0.40), checker);
      col = mix(base, vec3(0.72, 0.82, 0.73), line * 0.55);
    }
    vec3 n = normalize(vNormal);
    float diff = max(dot(n, normalize(vec3(0.45, 0.85, 0.35))), 0.0);
    col *= 0.62 + 0.38 * diff;
    float d = distance(vWorld, uEye);
    float fog = smoothstep(uFogStart, uFogEnd, d);
    col = mix(col, uFogColor, fog);
    gl_FragColor = vec4(col, 1.0);
  }
`);
const objLoc = {
  aPos: gl.getAttribLocation(objProgram, 'aPos'),
  aNormal: gl.getAttribLocation(objProgram, 'aNormal'),
  uVP: gl.getUniformLocation(objProgram, 'uVP'),
  uModel: gl.getUniformLocation(objProgram, 'uModel'),
  uColor: gl.getUniformLocation(objProgram, 'uColor'),
  uEye: gl.getUniformLocation(objProgram, 'uEye'),
  uFogColor: gl.getUniformLocation(objProgram, 'uFogColor'),
  uFogStart: gl.getUniformLocation(objProgram, 'uFogStart'),
  uFogEnd: gl.getUniformLocation(objProgram, 'uFogEnd'),
  uMode: gl.getUniformLocation(objProgram, 'uMode')
};

const skyProgram = makeProgram(`
  attribute vec2 aPos;
  varying vec2 vNdc;
  void main() {
    vNdc = aPos;
    gl_Position = vec4(aPos, 0.999, 1.0);
  }
`, `
  precision mediump float;
  varying vec2 vNdc;
  uniform mat4 uInvVP;
  uniform vec3 uEye;
  void main() {
    vec4 p = uInvVP * vec4(vNdc, 1.0, 1.0);
    vec3 dir = normalize(p.xyz / p.w - uEye);
    float h = clamp(dir.y, 0.0, 1.0);
    vec3 horizon = vec3(0.78, 0.88, 0.96);
    vec3 zenith  = vec3(0.23, 0.50, 0.86);
    vec3 col = mix(horizon, zenith, pow(h, 0.65));
    if (dir.y < 0.0) col = mix(horizon, vec3(0.62, 0.72, 0.78), clamp(-dir.y * 2.0, 0.0, 1.0));
    float sun = pow(max(dot(dir, normalize(vec3(0.45, 0.52, -0.72))), 0.0), 180.0);
    col += vec3(1.0, 0.94, 0.78) * sun * 0.95;
    gl_FragColor = vec4(col, 1.0);
  }
`);
const skyLoc = {
  aPos: gl.getAttribLocation(skyProgram, 'aPos'),
  uInvVP: gl.getUniformLocation(skyProgram, 'uInvVP'),
  uEye: gl.getUniformLocation(skyProgram, 'uEye')
};

// 立方体几何
const cubeFaces = [
  { n:[1,0,0],  v:[[.5,-.5,.5],[.5,-.5,-.5],[.5,.5,-.5],[.5,.5,.5]] },
  { n:[-1,0,0], v:[[-.5,-.5,-.5],[-.5,-.5,.5],[-.5,.5,.5],[-.5,.5,-.5]] },
  { n:[0,1,0],  v:[[-.5,.5,.5],[.5,.5,.5],[.5,.5,-.5],[-.5,.5,-.5]] },
  { n:[0,-1,0], v:[[-.5,-.5,-.5],[.5,-.5,-.5],[.5,-.5,.5],[-.5,-.5,.5]] },
  { n:[0,0,1],  v:[[-.5,-.5,.5],[.5,-.5,.5],[.5,.5,.5],[-.5,.5,.5]] },
  { n:[0,0,-1], v:[[.5,-.5,-.5],[-.5,-.5,-.5],[-.5,.5,-.5],[.5,.5,-.5]] }
];
const cubeData = [];
const cubeIdx = [];
cubeFaces.forEach((f, fi) => {
  f.v.forEach(v => cubeData.push(v[0], v[1], v[2], f.n[0], f.n[1], f.n[2]));
  const b = fi * 4;
  cubeIdx.push(b, b+1, b+2, b, b+2, b+3);
});
const cubeVbo = gl.createBuffer();
gl.bindBuffer(gl.ARRAY_BUFFER, cubeVbo);
gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(cubeData), gl.STATIC_DRAW);
const cubeIbo = gl.createBuffer();
gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, cubeIbo);
gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint16Array(cubeIdx), gl.STATIC_DRAW);

// 原创程序化生成的 16×16 像素草方块纹理（近邻采样，1 格 = 1 米）
function createGrassTexture() {
  const c = document.createElement('canvas');
  c.width = c.height = 16;
  const ctx = c.getContext('2d');
  let seed = 20261224;
  const rnd = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
  const palette = ['#79c44f', '#71bb47', '#85ce5b', '#69b242', '#8fd567', '#5fa638', '#7ec853'];
  for (let y = 0; y < 16; y++) {
    for (let x = 0; x < 16; x++) {
      ctx.fillStyle = palette[Math.floor(rnd() * palette.length)];
      ctx.fillRect(x, y, 1, 1);
    }
  }
  const tex = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, tex);
  gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, c);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.REPEAT);
  return tex;
}
const grassTexture = createGrassTexture();

const groundProgram = makeProgram(`
  attribute vec3 aPos;
  attribute vec2 aUv;
  uniform mat4 uVP;
  varying vec2 vUv;
  varying vec3 vWorld;
  void main() {
    vUv = aUv;
    vWorld = aPos;
    gl_Position = uVP * vec4(aPos, 1.0);
  }
`, `
  precision mediump float;
  varying vec2 vUv;
  varying vec3 vWorld;
  uniform sampler2D uTex;
  uniform vec3 uEye;
  uniform vec3 uFogColor;
  uniform float uFogStart;
  uniform float uFogEnd;
  void main() {
    vec3 col = texture2D(uTex, vUv).rgb;
    // 方块明暗微差与极淡的 1 米方格边线
    float tile = fract(sin(dot(floor(vUv), vec2(12.9898, 78.233))) * 43758.5453);
    col *= 0.93 + 0.14 * tile;
    vec2 f = abs(fract(vUv - 0.5) - 0.5);
    float edge = 1.0 - smoothstep(0.0, 0.025, min(f.x, f.y));
    col *= 1.0 - edge * 0.10;
    float d = distance(vWorld, uEye);
    col = mix(col, uFogColor, smoothstep(uFogStart, uFogEnd, d));
    gl_FragColor = vec4(col, 1.0);
  }
`);
const groundLoc = {
  aPos: gl.getAttribLocation(groundProgram, 'aPos'),
  aUv: gl.getAttribLocation(groundProgram, 'aUv'),
  uVP: gl.getUniformLocation(groundProgram, 'uVP'),
  uTex: gl.getUniformLocation(groundProgram, 'uTex'),
  uEye: gl.getUniformLocation(groundProgram, 'uEye'),
  uFogColor: gl.getUniformLocation(groundProgram, 'uFogColor'),
  uFogStart: gl.getUniformLocation(groundProgram, 'uFogStart'),
  uFogEnd: gl.getUniformLocation(groundProgram, 'uFogEnd')
};

// 地面（大平面，面朝上；每顶点 pos3 + normal3 + uv2）
const groundVbo = gl.createBuffer();
gl.bindBuffer(gl.ARRAY_BUFFER, groundVbo);
gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([
  -600,0,-600,  0,1,0,  -600,-600,
   600,0, 600,  0,1,0,   600, 600,
   600,0,-600,  0,1,0,   600,-600,
  -600,0,-600,  0,1,0,  -600,-600,
  -600,0, 600,  0,1,0,  -600, 600,
   600,0, 600,  0,1,0,   600, 600
]), gl.STATIC_DRAW);

// 全屏三角形（天空）
const skyVbo = gl.createBuffer();
gl.bindBuffer(gl.ARRAY_BUFFER, skyVbo);
gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1,-1, 3,-1, -1,3]), gl.STATIC_DRAW);

const FOG_COLOR = [0.78, 0.88, 0.96];
const FOG_START = 65;
const FOG_END = 260;

// 原创体素白云
const clouds = [];
for (let i = 0; i < 14; i++) {
  const ang = i * 2.39996;
  const r = 35 + (i * 17) % 90;
  clouds.push({
    x: Math.cos(ang) * r, y: 34 + (i % 3) * 5, z: Math.sin(ang) * r,
    w: 7 + (i % 4) * 2, d: 4 + (i % 3) * 2
  });
}

function drawBox(pivot, size, color, yaw = 0, swing = 0, pivotOffset = 0, vp = null) {
  let model = mat4Translate(pivot[0], pivot[1], pivot[2]);
  if (yaw) model = mat4Mul(model, mat4AvatarYaw(yaw));
  if (swing) model = mat4Mul(model, mat4RotX(swing));
  if (pivotOffset) model = mat4Mul(model, mat4Translate(0, -pivotOffset, 0));
  model = mat4Mul(model, mat4Scale(size[0], size[1], size[2]));
  gl.uniformMatrix4fv(objLoc.uModel, false, model);
  gl.uniform3fv(objLoc.uColor, color);
  gl.bindBuffer(gl.ARRAY_BUFFER, cubeVbo);
  gl.vertexAttribPointer(objLoc.aPos, 3, gl.FLOAT, false, 24, 0);
  gl.vertexAttribPointer(objLoc.aNormal, 3, gl.FLOAT, false, 24, 12);
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, cubeIbo);
  gl.drawElements(gl.TRIANGLES, 36, gl.UNSIGNED_SHORT, 0);
}

function localToWorld(pos, yaw, lx, ly, lz) {
  const c = Math.cos(yaw), s = Math.sin(yaw);
  return [pos[0] + lx * c - lz * s, pos[1] + ly, pos[2] + lx * s + lz * c];
}

/** 原创体素方块人：1.8 米高，含双臂与脸部细节；第一人称不绘制角色，也就没有手臂与挥舞动作 */
function drawAvatar(p, time, vp) {
  const base = hexToRgb(p.color);
  const legCol = shade(base, 0.72);
  const armCol = shade(base, 0.92);
  const skin = [0.86, 0.68, 0.52];
  const eyeCol = [0.12, 0.14, 0.18];
  const seed = p.id ? p.id.charCodeAt(0) : 1;
  const phase = p.moving ? Math.sin(time * 9 + seed) * 0.55 : 0;
  const origin = [p.rx, p.ry, p.rz];
  const yaw = p.ryaw;

  // 双腿（0.25 × 0.75 × 0.25）
  const hipL = localToWorld(origin, yaw, -0.125, 0.75, 0);
  const hipR = localToWorld(origin, yaw,  0.125, 0.75, 0);
  drawBox(hipL, [0.25, 0.75, 0.25], legCol, yaw,  phase, 0.375, vp);
  drawBox(hipR, [0.25, 0.75, 0.25], legCol, yaw, -phase, 0.375, vp);

  // 躯干（0.5 × 0.75 × 0.25）
  const torso = localToWorld(origin, yaw, 0, 0.925, 0);
  drawBox(torso, [0.50, 0.75, 0.25], base, yaw, 0, 0, vp);

  // 双臂（0.20 × 0.65 × 0.25）：衣袖 + 手部，静态垂下，不做挥臂/挥拳动画
  for (const side of [-1, 1]) {
    const x = side * 0.35;
    drawBox(localToWorld(origin, yaw, x, 1.06, 0),  [0.20, 0.49, 0.25], armCol, yaw, 0, 0, vp);
    drawBox(localToWorld(origin, yaw, x, 0.735, 0), [0.20, 0.16, 0.25], skin,   yaw, 0, 0, vp);
  }

  // 方块头（0.5 立方）+ 像素眼睛/嘴 + 发顶
  const head = localToWorld(origin, yaw, 0, 1.55, 0);
  drawBox(head, [0.50, 0.50, 0.50], skin, yaw, 0, 0, vp);
  const eyeL = localToWorld(origin, yaw, -0.11, 1.60, -0.255);
  const eyeR = localToWorld(origin, yaw,  0.11, 1.60, -0.255);
  drawBox(eyeL, [0.09, 0.09, 0.02], eyeCol, yaw, 0, 0, vp);
  drawBox(eyeR, [0.09, 0.09, 0.02], eyeCol, yaw, 0, 0, vp);
  const mouth = localToWorld(origin, yaw, 0, 1.43, -0.255);
  drawBox(mouth, [0.16, 0.045, 0.02], shade(skin, 0.55), yaw, 0, 0, vp);
  const hair = localToWorld(origin, yaw, 0, 1.79, 0);
  drawBox(hair, [0.52, 0.09, 0.52], shade(base, 0.48), yaw, 0, 0, vp);
}

/* ========================= 设置 ========================= */
const SETTINGS_KEY = 'tiny7249.settings';
const TOKEN_KEY = 'tiny7249.token';
const defaultSettings = {
  fov: 75,
  sens: 1.0,
  speed: 6,
  jump: 6.5,
  thirdPerson: false,
  showNames: true,
  nickname: ''
};
let settings = Object.assign({}, defaultSettings);
try {
  const saved = JSON.parse(localStorage.getItem(SETTINGS_KEY) || '{}');
  settings = Object.assign(settings, saved);
} catch (_) {}

function saveSettings() {
  try { localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings)); } catch (_) {}
}

// 登录会话令牌：同一浏览器自动登录同一个游戏号与权限
let authToken = null;
let authAccount = '';
let authMode = 'login';
try { authToken = localStorage.getItem(TOKEN_KEY); } catch (_) {}
function saveToken(token, account) {
  authToken = token || null;
  authAccount = account || '';
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch (_) {}
}

/* ========================= 状态 ========================= */
const local = {
  x: 0, y: 0, z: 0,
  vy: 0, onGround: true,
  yaw: 0, pitch: 0,
  moving: false
};
const remote = new Map(); // id -> 远端玩家插值状态
const tags = new Map();
let myId = null, myName = '-', myColor = '#ffffff';
let myLevel = 1, myMode = 's', amOwner = false, jfr = false;
let flying = false, lastSpaceTap = 0, prevSpace = false;
let connected = false;
let ws = null, reconnectTimer = null, helpTimer = null;
let pingSentAt = 0, rtt = 0;
let uiMode = 'auth'; // auth | start | play | esc | chat | debug | blocked | offline
let blockReason = null, kickedToMenu = false, offlineReason = null;
const keys = Object.create(null);
let deviceMode = null; // null=尚未选择 | 'mobile' | 'desktop'
const joy = { x: 0, y: 0, active: false, id: null };
let mobileJumpActive = false, mobileDownActive = false;
let lookId = null, lookX = 0, lookY = 0;
let fps = 60, frames = 0, fpsTime = performance.now();

const el = {
  deviceOverlay: document.getElementById('deviceOverlay'),
  iosHelpOverlay: document.getElementById('iosHelpOverlay'),
  iosHelpCloseBtn: document.getElementById('iosHelpCloseBtn'),
  joyBase: document.getElementById('joyBase'),
  joyKnob: document.getElementById('joyKnob'),
  mobileChatBtn: document.getElementById('mobileChatBtn'),
  mobileEscBtn: document.getElementById('mobileEscBtn'),
  mobileConfigBtn: document.getElementById('mobileConfigBtn'),
  mobileFullscreenBtn: document.getElementById('mobileFullscreenBtn'),
  mobileJumpBtn: document.getElementById('mobileJumpBtn'),
  mobileDownBtn: document.getElementById('mobileDownBtn'),
  names: document.getElementById('names'),
  netState: document.getElementById('netState'),
  onlineCount: document.getElementById('onlineCount'),
  myName: document.getElementById('myName'),
  myAccountHud: document.getElementById('myAccountHud'),
  myCoords: document.getElementById('myCoords'),
  chatLog: document.getElementById('chatLog'),
  chatInput: document.getElementById('chatInput'),
  escOverlay: document.getElementById('escOverlay'),
  debugOverlay: document.getElementById('debugOverlay'),
  startOverlay: document.getElementById('startOverlay'),
  startState: document.getElementById('startState'),
  blockOverlay: document.getElementById('blockOverlay'),
  startState: document.getElementById('startState'),
  fovRange: document.getElementById('fovRange'),
  fovValue: document.getElementById('fovValue'),
  sensRange: document.getElementById('sensRange'),
  sensValue: document.getElementById('sensValue'),
  viewMode: document.getElementById('viewMode'),
  myAccountDisplay: document.getElementById('myAccountDisplay'),
  nicknameInput: document.getElementById('nicknameInput'),
  nicknameSaveBtn: document.getElementById('nicknameSaveBtn'),
  authOverlay: document.getElementById('authOverlay'),
  authAccount: document.getElementById('authAccount'),
  authPassword: document.getElementById('authPassword'),
  authPassword2: document.getElementById('authPassword2'),
  authConfirmField: document.getElementById('authConfirmField'),
  authError: document.getElementById('authError'),
  authSubmitBtn: document.getElementById('authSubmitBtn'),
  authHelp: document.getElementById('authHelp'),
  netBox: document.getElementById('netBox'),
  offlineOverlay: document.getElementById('offlineOverlay'),
  offlineReason: document.getElementById('offlineReason'),
  logoutBtn: document.getElementById('logoutBtn'),
  configBtn: document.getElementById('configBtn'),
  showNames: document.getElementById('showNames'),
  myLevel: document.getElementById('myLevel'),
  myMode: document.getElementById('myMode'),
  helpBanner: document.getElementById('helpBanner'),
  blockReason: document.getElementById('blockReason'),
  onlineBadge: document.getElementById('onlineBadge'),
  enterBtn: document.getElementById('enterBtn'),
  speedRange: document.getElementById('speedRange'),
  speedValue: document.getElementById('speedValue'),
  jumpRange: document.getElementById('jumpRange'),
  jumpValue: document.getElementById('jumpValue'),
  debugStats: document.getElementById('debugStats')
};

function updateSettingsUI() {
  el.fovRange.value = settings.fov;
  el.fovValue.textContent = settings.fov + '°';
  el.sensRange.value = settings.sens;
  el.sensValue.textContent = settings.sens.toFixed(1) + 'x';
  el.viewMode.value = settings.thirdPerson ? 'third' : 'first';
  el.myAccountDisplay.textContent = authAccount || '-';
  el.nicknameInput.value = settings.nickname || myName;
  el.showNames.checked = Boolean(settings.showNames);
  el.speedRange.value = settings.speed;
  el.speedValue.textContent = settings.speed.toFixed(1) + ' 米/秒';
  el.jumpRange.value = settings.jump;
  el.jumpValue.textContent = settings.jump.toFixed(1);
}
updateSettingsUI();

function updateStatusUI() {
  const online = remote.size + (connected ? 1 : 0);
  el.netState.textContent = connected ? '在线' : '连接中 / 已断开';
  el.netState.className = connected ? 'val' : 'offline';
  el.onlineCount.textContent = String(online);
  el.myName.textContent = myName;
  el.myAccountHud.textContent = authAccount || '-';
  el.myAccountDisplay.textContent = authAccount || '-';
  el.myLevel.textContent = 'OP' + myLevel + (amOwner ? ' · 服主' : '');
  el.myLevel.className = myLevel >= 4 ? 'val op-badge' : 'val';
  el.configBtn.style.display = myLevel >= 3 ? '' : 'none';
  el.mobileConfigBtn.style.display = (deviceMode === 'mobile' && myLevel >= 3) ? '' : 'none';
  el.mobileDownBtn.style.display = (deviceMode === 'mobile' && flying) ? '' : 'none';
  el.myMode.textContent = (myMode === 'c' ? '创造' : '生存') + (flying ? ' · 飞行中' : '') + (jfr && myMode === 'c' ? ' · 禁飞' : '');
  el.onlineBadge.textContent = online + ' 人';
  if (uiMode === 'start') {
    if (kickedToMenu) {
      el.startState.textContent = '你已被踢出服务器 · 点击下方服务器即可重新连接';
    } else if (connected) {
      el.startState.textContent = `已连接 · 游戏号 ${authAccount} · 昵称 ${myName}（OP${myLevel}）`;
    } else {
      el.startState.textContent = '正在连接服务器…';
    }
  }
  if (uiMode === 'offline') {
    el.netState.textContent = '服务器未运行';
    el.netState.className = 'offline';
  }
  if (uiMode === 'auth') {
    el.netState.textContent = '等待登录';
    el.netState.className = 'offline';
  }
  if (uiMode === 'debug') {
    el.debugStats.innerHTML =
      `FPS：<b>${fps}</b> &nbsp; 网络延迟：<b>${rtt ? rtt + ' ms' : '-'}</b><br>` +
      `在线人数：<b>${online}</b> &nbsp; 游戏号：<b>${escapeHtml(authAccount)}</b> &nbsp; 昵称：<b>${escapeHtml(myName)}</b> &nbsp; 权限：<b>OP${myLevel}</b><br>` +
      `游戏模式：<b>${myMode === 'c' ? '创造' : '生存'}${flying ? '（飞行）' : ''}</b> &nbsp; 禁飞：<b>${jfr ? '是' : '否'}</b><br>` +
      `位置：<b>${local.x.toFixed(1)}, ${local.y.toFixed(1)}, ${local.z.toFixed(1)}</b> &nbsp; FOV：<b>${settings.fov}°</b>`;
  }
}

function showBlocked(reason) {
  blockReason = reason || '你已被加入黑名单';
  offlineReason = null;
  connected = false;
  kickedToMenu = false;
  if (reconnectTimer) { clearTimeout(reconnectTimer); reconnectTimer = null; }
  if (ws) { try { ws.close(); } catch (_) {} ws = null; }
  el.blockReason.textContent = blockReason;
  setUI('blocked');
}
function showOffline(reason) {
  offlineReason = reason || '无法连接到服务器';
  blockReason = null;
  connected = false;
  kickedToMenu = false;
  myId = null;
  remote.clear();
  clearTags();
  if (reconnectTimer) { clearTimeout(reconnectTimer); reconnectTimer = null; }
  if (document.pointerLockElement) document.exitPointerLock();
  el.offlineReason.textContent = offlineReason;
  setUI('offline');
}
function showAuth(message) {
  offlineReason = null;
  blockReason = null;
  connected = false;
  kickedToMenu = false;
  myId = null;
  remote.clear();
  clearTags();
  if (reconnectTimer) { clearTimeout(reconnectTimer); reconnectTimer = null; }
  if (ws) { try { ws.close(); } catch (_) {} ws = null; }
  if (document.pointerLockElement) document.exitPointerLock();
  el.authError.textContent = message || '';
  el.authError.classList.toggle('show', !!message);
  setUI('auth');
  if (message) el.authAccount.focus();
}
function showHelpBanner(m) {
  el.helpBanner.innerHTML = `<b>${escapeHtml(m.from)}</b> 向你发送了帮助请求 · 坐标 <b>${m.x}, ${m.y}, ${m.z}</b>`;
  el.helpBanner.classList.add('show');
  clearTimeout(helpTimer);
  helpTimer = setTimeout(() => el.helpBanner.classList.remove('show'), 3000);
}
function triggerDownload(filename, content) {
  const blob = new Blob([content], { type: 'text/plain;charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = filename || 'download.txt';
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 3000);
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
function timeStr(ts) {
  const d = new Date(ts * 1000);
  return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
}
function addChatLine(m) {
  const line = document.createElement('div');
  line.className = 'chat-line' + (m.system ? ' system' : '');
  const t = document.createElement('span');
  t.className = 'time';
  t.textContent = '[' + timeStr(m.t) + ']';
  const who = document.createElement('span');
  who.className = 'who';
  who.style.color = m.color || '#9fb3d1';
  who.textContent = m.system ? '· ' + m.name + ' ' : m.name + ':';
  const msg = document.createElement('span');
  msg.className = 'msg';
  msg.textContent = m.system ? m.text : ' ' + m.text;
  line.append(t, who, msg);
  const log = el.chatLog;
  const atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
  log.appendChild(line);
  while (log.children.length > 150) log.removeChild(log.firstChild);
  if (atBottom) log.scrollTop = log.scrollHeight;
}

/* ========================= 网络与账号会话 ========================= */
function send(obj) {
  if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(obj));
}
function checkServerState() {
  return fetch('/api/check?token=' + encodeURIComponent(authToken || ''))
    .then(async (r) => {
      if (r.status === 403) return { state: 'blocked', reason: '你已被加入黑名单或禁止访问' };
      if (!r.ok) return { state: 'offline' };
      const d = await r.json();
      if (!d.authenticated) return { state: 'auth', reason: d.reason, single: !!d.single };
      if (!d.ok) return { state: 'blocked', reason: d.reason };
      if (d.name) authAccount = d.name;
      return { state: 'ok' };
    })
    .catch(() => ({ state: 'offline' }));
}
function connect() {
  if (blockReason || offlineReason || !authToken) return;
  kickedToMenu = false;
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
  const url = `${proto}//${location.host}/ws?token=${encodeURIComponent(authToken)}`;
  ws = new WebSocket(url);
  ws.onopen = () => {
    connected = true;
    offlineReason = null;
    rtt = 0;
    send({ type: 'hello' });
    if (uiMode === 'offline' || uiMode === 'start') setUI('play');
    updateStatusUI();
  };
  ws.onmessage = (ev) => {
    let m;
    try { m = JSON.parse(ev.data); } catch (_) { return; }
    handleMessage(m);
  };
  ws.onclose = () => {
    connected = false;
    ws = null;
    myId = null;
    remote.clear();
    clearTags();
    updateStatusUI();
    if (blockReason || offlineReason) return;
    if (kickedToMenu) {
      setUI('start');
      if (reconnectTimer) clearTimeout(reconnectTimer);
      return;
    }
    if (reconnectTimer) clearTimeout(reconnectTimer);
    checkServerState().then((res) => {
      if (res.state === 'blocked') showBlocked(res.reason || '你已被加入黑名单');
      else if (res.state === 'auth') {
        saveToken(null, '');
        showAuth('登录已失效，请重新登录');
      } else showOffline('服务器已关闭（/stop 或 Ctrl+C）');
    });
  };
  ws.onerror = () => {};
}
function bootCheck() {
  checkServerState().then((res) => {
    if (res.state === 'offline') showOffline('服务器已关闭或未启动（对应端口无响应）');
    else if (res.state === 'blocked') showBlocked(res.reason || '你已被加入黑名单');
    else if (res.state === 'auth') {
      if (res.single) {
        // 桌面客户端单人存档：免注册免登录自动进入（作弊开启时服务端直接给 OP4）
        fetch('/api/single').then(r => r.ok ? r.json() : null).then(d => {
          if (d && d.ok) {
            saveToken(d.token, d.name);
            authAccount = d.name;
            myLevel = d.level || 1;
            settings.nickname = d.nickname || d.name;
            myName = settings.nickname;
            saveSettings();
            setUI('play');
            connect();
          } else showAuth('');
        }).catch(() => showAuth(''));
        return;
      }
      saveToken(null, '');
      showAuth('');
      fetch('/api/suggest').then(r => r.json())
        .then(d => { if (d.name && !el.authAccount.value) el.authAccount.value = d.name; })
        .catch(() => {});
    } else connect();
  });
}
function setAuthMode(mode) {
  authMode = mode;
  document.querySelectorAll('.auth-tab').forEach(b => b.classList.toggle('active', b.dataset.tab === mode));
  const reg = mode === 'register';
  el.authConfirmField.style.display = reg ? 'block' : 'none';
  el.authPassword.autocomplete = reg ? 'new-password' : 'current-password';
  el.authSubmitBtn.textContent = reg ? '注册并进入' : '登录并进入';
  el.authHelp.innerHTML = reg
    ? '游戏号即你在游戏中的角色名，注册后保存在服主本机 JSON。<br>同一浏览器会记住登录状态，无需每次输入。'
    : '已注册玩家直接输入游戏号和密码登录。<br>同一浏览器会记住登录状态，无需每次输入。';
  el.authError.classList.remove('show');
}
function submitAuth() {
  const account = el.authAccount.value.trim();
  const password = el.authPassword.value;
  const password2 = el.authPassword2.value;
  if (account.length < 2) { el.authError.textContent = '游戏号至少 2 个字符'; el.authError.classList.add('show'); return; }
  if (password.length < 4) { el.authError.textContent = '密码至少 4 个字符'; el.authError.classList.add('show'); return; }
  if (authMode === 'register' && password !== password2) {
    el.authError.textContent = '两次输入的密码不一致'; el.authError.classList.add('show'); return;
  }
  el.authSubmitBtn.disabled = true;
  el.authError.classList.remove('show');
  fetch(authMode === 'register' ? '/api/register' : '/api/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ account, password })
  }).then(r => r.json()).then((d) => {
    el.authSubmitBtn.disabled = false;
    if (!d.ok) {
      el.authError.textContent = d.message || '操作失败';
      el.authError.classList.add('show');
      return;
    }
    el.authPassword.value = '';
    el.authPassword2.value = '';
    if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
    saveToken(d.token, d.name);
    authAccount = d.name;
    myLevel = d.level || 1;
    settings.nickname = d.nickname || d.name;
    myName = settings.nickname;
    saveSettings();
    setUI('play');
    connect();
  }).catch(() => {
    el.authSubmitBtn.disabled = false;
    el.authError.textContent = '无法连接服务器，请稍后重试';
    el.authError.classList.add('show');
  });
}
function loadNetworkInfo() {
  fetch('/api/network').then(r => r.ok ? r.json() : null).then(d => {
    if (!d || !d.ok) return;
    const link = (u) => `<a href="${escapeHtml(u)}">${escapeHtml(u)}</a>`;
    const lines = [];
    if (d.bind && d.bind !== '0.0.0.0' && d.bind !== '127.0.0.1') {
      lines.push(`<b>绑定地址：</b>${link(`http://${d.bind}:${d.port}`)}（已限定该网卡，localhost 不可用）`);
    } else if (d.local_urls && d.local_urls.length) {
      lines.push('<b>本机：</b>' + d.local_urls.map(link).join(' · '));
    }
    const primary = d.primary_lan;
    const others = (d.lan_urls || []).filter(u => u !== primary);
    if (primary) {
      lines.push('<b>局域网（同一 WiFi · 推荐）：</b>' + link(primary));
    }
    if (others.length) {
      lines.push('<b>其他私网网卡：</b>' + others.map(link).join(' · '));
    }
    if (!primary && !others.length) {
      lines.push('<b>局域网：</b>未检测到 192.168 私网 IP');
    }
    lines.push(`<b>内网穿透：</b>将本机 ${d.port} 端口映射为 HTTP 即可`);
    el.netBox.innerHTML = lines.join('<br>');
    el.netBox.classList.add('show');
  }).catch(() => {});
}
/* EXE 启动器传入的登录凭据：仅用地址栏 #token= 本地传递，随后立即清除 */
try {
  const m = location.hash.match(/[#&]token=([^&]+)/);
  if (m) {
    saveToken(decodeURIComponent(m[1]), '');
    history.replaceState(null, '', location.pathname + location.search);
  }
} catch (_) {}
loadNetworkInfo();
function chooseDevice(mode) {
  deviceMode = mode;
  document.body.classList.toggle('mobile', mode === 'mobile');
  el.deviceOverlay.classList.remove('show');
  bootCheck();
}
document.getElementById('deviceMobileBtn').addEventListener('click', () => chooseDevice('mobile'));
document.getElementById('deviceDesktopBtn').addEventListener('click', () => chooseDevice('desktop'));
function clearTags() {
  for (const node of tags.values()) node.remove();
  tags.clear();
}
function ensureRemote(p) {
  let r = remote.get(p.id);
  if (!r) {
    r = {
      id: p.id, name: p.name, color: p.color,
      level: p.level || 1, mode: p.gamemode || 's',
      rx: p.x, ry: p.y, rz: p.z, ryaw: p.yaw || 0,
      tx: p.x, ty: p.y, tz: p.z, tyaw: p.yaw || 0,
      moving: false, lastUpdate: performance.now()
    };
    remote.set(p.id, r);
  } else {
    if (p.level) r.level = p.level;
    if (p.gamemode) r.mode = p.gamemode;
  }
  return r;
}
function handleMessage(m) {
  switch (m.type) {
    case 'init': {
      myId = m.id;
      authAccount = m.account || authAccount || m.name;
      myName = m.nickname || m.name;
      settings.nickname = myName;
      saveSettings();
      myColor = m.color;
      myLevel = m.level || 1;
      myMode = m.gamemode || 's';
      amOwner = !!m.owner;
      jfr = !!m.jfr;
      flying = false;
      local.x = m.spawn.x; local.y = m.spawn.y; local.z = m.spawn.z;
      local.yaw = m.spawn.yaw || 0;
      local.pitch = 0;
      local.vy = 0;
      remote.clear();
      clearTags();
      el.chatLog.innerHTML = '';
      (m.chat || []).forEach(addChatLine);
      (m.players || []).forEach(p => { if (p.id !== myId) ensureRemote(p); });
      updateSettingsUI();
      updateStatusUI();
      if (uiMode === 'auth' || uiMode === 'start') setUI('play');
      break;
    }
    case 'join': {
      if (m.player && m.player.id !== myId) ensureRemote(m.player);
      updateStatusUI();
      break;
    }
    case 'leave': {
      remote.delete(m.id);
      const tag = tags.get(m.id);
      if (tag) { tag.remove(); tags.delete(m.id); }
      updateStatusUI();
      break;
    }
    case 'move': {
      let r = remote.get(m.id);
      if (!r) { r = ensureRemote({ id: m.id, name: '玩家', color: '#9fb3d1', x: m.x, y: m.y, z: m.z, yaw: m.yaw }); }
      r.tx = m.x; r.ty = m.y; r.tz = m.z; r.tyaw = m.yaw || 0;
      r.tmoving = !!m.moving;
      r.lastUpdate = performance.now();
      break;
    }
    case 'teleport': {
      if (m.id === myId) {
        local.x = m.x; local.y = m.y; local.z = m.z;
        local.vy = 0; local.onGround = m.y <= 0.01; flying = false;
      } else {
        const r = remote.get(m.id);
        if (r) { r.rx = r.tx = m.x; r.ry = r.ty = m.y; r.rz = r.tz = m.z; }
      }
      break;
    }
    case 'rename': {
      if (m.id === myId) {
        myName = m.name;
        settings.nickname = myName;
        saveSettings();
        el.nicknameInput.value = myName;
        el.myName.textContent = myName;
        updateStatusUI();
      } else {
        const r = remote.get(m.id);
        if (r) r.name = m.name;
      }
      break;
    }
    case 'perm': {
      myLevel = m.level || 1;
      amOwner = !!m.owner;
      if (m.gamemode) myMode = m.gamemode;
      if (typeof m.jfr === 'boolean') jfr = m.jfr;
      if (myLevel < 3 && uiMode === 'debug') setUI('play');
      updateStatusUI();
      break;
    }
    case 'rules': {
      jfr = !!m.jfr;
      if (jfr && flying) { flying = false; addChatLine({ t: Date.now()/1000, name: '系统', color: '#ff8b8b', text: '服主已禁止游戏内飞行', system: true }); }
      updateStatusUI();
      break;
    }
    case 'gamemode': {
      myMode = m.mode;
      if (myMode !== 'c') flying = false;
      if (typeof m.jfr === 'boolean') jfr = m.jfr;
      updateStatusUI();
      break;
    }
    case 'gamemode_state': {
      const r = remote.get(m.id);
      if (r) r.mode = m.mode;
      break;
    }
    case 'help_request': {
      showHelpBanner(m);
      break;
    }
    case 'cmd_result': {
      if (m.text) addChatLine({ t: Date.now() / 1000, name: m.ok ? '指令' : '指令错误',
                                color: m.ok ? '#7de2c3' : '#ff8b8b', text: m.text, system: true });
      break;
    }
    case 'download': {
      triggerDownload(m.filename, m.content);
      break;
    }
    case 'kick': {
      kickedToMenu = true;
      el.helpBanner.classList.remove('show');
      if (ws) ws.close();
      setUI('start');
      break;
    }
    case 'banned': {
      showBlocked(m.reason || '你已被加入黑名单');
      break;
    }
    case 'chat': {
      if (m.message) addChatLine(m.message);
      break;
    }
    case 'pong': {
      if (pingSentAt) rtt = Math.round(performance.now() - pingSentAt);
      break;
    }
  }
}

/* ========================= UI 状态机 ========================= */
function lockPointer() {
  if (deviceMode === 'mobile') return; // 手机端用滑动旋转视角，不请求指针锁定
  if (document.pointerLockElement !== canvas && canvas.requestPointerLock) {
    try {
      const ret = canvas.requestPointerLock();
      if (ret && ret.catch) ret.catch(() => {});
    } catch (_) {}
  }
}
function setUI(mode) {
  uiMode = mode;
  el.escOverlay.classList.toggle('show', mode === 'esc');
  el.debugOverlay.classList.toggle('show', mode === 'debug');
  el.startOverlay.classList.toggle('show', mode === 'start');
  el.blockOverlay.classList.toggle('show', mode === 'blocked');
  el.offlineOverlay.classList.toggle('show', mode === 'offline');
  el.authOverlay.classList.toggle('show', mode === 'auth');
  document.body.classList.toggle('chat-open', mode === 'chat');
  document.body.classList.toggle('touch-play', deviceMode === 'mobile' && mode === 'play');
  document.getElementById('crosshair').style.display = (mode === 'play') ? 'block' : 'none';
  updateStatusUI();
}
function enterGame() {
  if (blockReason || offlineReason) return;
  if (!authToken) { showAuth(''); return; }
  if (kickedToMenu || (!connected && !reconnectTimer && !ws)) {
    kickedToMenu = false;
    connect();
  }
  setUI('play');
  lockPointer();
}
function openEsc() {
  updateSettingsUI();
  setUI('esc');
  if (document.pointerLockElement) document.exitPointerLock();
}
function openChat() {
  setUI('chat');
  if (document.pointerLockElement) document.exitPointerLock();
  el.chatInput.value = '';
  setTimeout(() => el.chatInput.focus(), 0);
}
function closeChat() {
  el.chatInput.blur();
  setUI('play');
  lockPointer();
}
function toggleDebug() {
  if (uiMode === 'auth' || uiMode === 'offline' || uiMode === 'blocked' || uiMode === 'start') return;
  if (uiMode !== 'debug' && myLevel < 3) {
    addChatLine({ t: Date.now() / 1000, name: '系统', color: '#ff8b8b',
                  text: '权限不足：仅 OP3 / OP4 可以打开配置页面（F5 / O）', system: true });
    return;
  }
  if (uiMode === 'debug') {
    setUI('play');
    lockPointer();
  } else {
    setUI('debug');
    if (document.pointerLockElement) document.exitPointerLock();
  }
}
function applyNickname() {
  const nick = el.nicknameInput.value.trim().slice(0, 20);
  if (!nick || !connected) return;
  el.nicknameInput.value = nick;
  send({ type: 'rename', name: nick });
}

document.addEventListener('pointerlockchange', () => {
  if (document.pointerLockElement === canvas) {
    if (uiMode !== 'chat') setUI('play');
  } else if (uiMode === 'play') {
    setUI('esc');
  }
});

document.getElementById('enterBtn').addEventListener('click', enterGame);
document.getElementById('serverCard').addEventListener('click', enterGame);
document.getElementById('resumeBtn').addEventListener('click', enterGame);
document.getElementById('debugCloseBtn').addEventListener('click', enterGame);
el.logoutBtn.addEventListener('click', () => { saveToken(null, ''); showAuth(''); });
el.nicknameSaveBtn.addEventListener('click', applyNickname);
el.configBtn.addEventListener('click', toggleDebug);
el.nicknameInput.addEventListener('keydown', (e) => {
  e.stopPropagation();
  if (e.key === 'Enter') { e.preventDefault(); applyNickname(); el.nicknameInput.blur(); }
});
el.authSubmitBtn.addEventListener('click', submitAuth);
document.querySelectorAll('.auth-tab').forEach(b => b.addEventListener('click', () => setAuthMode(b.dataset.tab)));
[el.authAccount, el.authPassword, el.authPassword2].forEach(inp => {
  inp.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Enter') submitAuth(); });
});
canvas.addEventListener('click', () => { if (uiMode === 'play') lockPointer(); });

function sendChatInput() {
  const text = el.chatInput.value.trim();
  if (text && connected) {
    if (text.startsWith('/')) send({ type: 'command', text: text.slice(1).trim() });
    else send({ type: 'chat', text });
  }
  el.chatInput.value = '';
  closeChat();
}
el.chatInput.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') {
    e.preventDefault();
    sendChatInput();
  } else if (e.key === 'Escape') {
    e.preventDefault();
    closeChat();
  }
  e.stopPropagation();
});
document.getElementById('chatSendBtn').addEventListener('click', sendChatInput);

/* ========================= 手机端触屏操作 ========================= */
function resetTouchInputs() {
  joy.x = 0; joy.y = 0; joy.active = false; joy.id = null;
  el.joyKnob.style.transform = 'translate(0px, 0px)';
  mobileJumpActive = false;
  mobileDownActive = false;
  lookId = null;
}
function updateJoy(e) {
  const rect = el.joyBase.getBoundingClientRect();
  const cx = rect.left + rect.width / 2, cy = rect.top + rect.height / 2;
  const max = rect.width / 2 - 26;
  let dx = e.clientX - cx, dy = e.clientY - cy;
  const d = Math.hypot(dx, dy);
  if (d > max) { dx = dx / d * max; dy = dy / d * max; }
  joy.x = dx / max; joy.y = dy / max;
  el.joyKnob.style.transform = `translate(${dx}px, ${dy}px)`;
}
el.joyBase.addEventListener('pointerdown', (e) => {
  if (deviceMode !== 'mobile' || uiMode !== 'play') return;
  e.preventDefault(); e.stopPropagation();
  joy.active = true; joy.id = e.pointerId;
  try { el.joyBase.setPointerCapture(e.pointerId); } catch (_) {}
  updateJoy(e);
});
el.joyBase.addEventListener('pointermove', (e) => {
  if (!joy.active || e.pointerId !== joy.id) return;
  e.preventDefault();
  updateJoy(e);
});
function endJoy(e) { if (joy.active && e.pointerId === joy.id) resetTouchInputs(); }
el.joyBase.addEventListener('pointerup', endJoy);
el.joyBase.addEventListener('pointercancel', endJoy);
el.joyBase.addEventListener('lostpointercapture', endJoy);

canvas.addEventListener('pointerdown', (e) => {
  if (deviceMode !== 'mobile' || uiMode !== 'play' || lookId !== null) return;
  lookId = e.pointerId; lookX = e.clientX; lookY = e.clientY;
  try { canvas.setPointerCapture(e.pointerId); } catch (_) {}
});
canvas.addEventListener('pointermove', (e) => {
  if (deviceMode !== 'mobile' || uiMode !== 'play' || e.pointerId !== lookId) return;
  const dx = e.clientX - lookX, dy = e.clientY - lookY;
  lookX = e.clientX; lookY = e.clientY;
  const s = 0.005 * settings.sens;
  local.yaw += dx * s;
  local.pitch = Math.max(-1.45, Math.min(1.45, local.pitch - dy * s));
});
function endLook(e) { if (e.pointerId === lookId) lookId = null; }
canvas.addEventListener('pointerup', endLook);
canvas.addEventListener('pointercancel', endLook);

function bindHold(btn, setter) {
  btn.addEventListener('pointerdown', (e) => {
    e.preventDefault(); e.stopPropagation();
    try { btn.setPointerCapture(e.pointerId); } catch (_) {}
    setter(true);
  });
  const off = (e) => { e.preventDefault(); setter(false); };
  btn.addEventListener('pointerup', off);
  btn.addEventListener('pointercancel', off);
  btn.addEventListener('lostpointercapture', off);
}
bindHold(el.mobileJumpBtn, (v) => { mobileJumpActive = v; });
bindHold(el.mobileDownBtn, (v) => { mobileDownActive = v; });

el.mobileChatBtn.addEventListener('click', () => { if (uiMode === 'play') openChat(); });
el.mobileEscBtn.addEventListener('click', () => { if (uiMode === 'play') openEsc(); });
el.mobileConfigBtn.addEventListener('click', () => { if (uiMode === 'play') toggleDebug(); });
// iPhone / iPad 的 Safari 不开放网页 Fullscreen API：改为引导「添加到主屏幕」实现真全屏
const supportsFullscreen = typeof document.documentElement.requestFullscreen === 'function'
  && !/iPhone|iPad|iPod/i.test(navigator.userAgent);
if (navigator.standalone) {
  el.mobileFullscreenBtn.style.display = 'none'; // 已从主屏幕全屏打开，无需按钮
} else if (!supportsFullscreen) {
  el.mobileFullscreenBtn.textContent = '全屏?';
}
el.mobileFullscreenBtn.addEventListener('click', () => {
  if (!supportsFullscreen) {
    el.iosHelpOverlay.classList.add('show');
    return;
  }
  if (!document.fullscreenElement) {
    const p = document.documentElement.requestFullscreen();
    if (p && p.catch) p.catch(() => { el.iosHelpOverlay.classList.add('show'); });
  } else if (document.exitFullscreen) {
    document.exitFullscreen().catch(() => {});
  }
});
document.addEventListener('fullscreenchange', () => {
  el.mobileFullscreenBtn.textContent = document.fullscreenElement ? '退出全屏' : '全屏';
});
el.iosHelpCloseBtn.addEventListener('click', () => el.iosHelpOverlay.classList.remove('show'));

// Safari 地址栏伸缩会改变可视区域，用 visualViewport 精确铺满可见高度
function syncViewportHeight() {
  const h = (window.visualViewport && window.visualViewport.height) || window.innerHeight;
  document.documentElement.style.setProperty('--app-h', Math.round(h) + 'px');
}
syncViewportHeight();
if (window.visualViewport) {
  window.visualViewport.addEventListener('resize', syncViewportHeight);
  window.visualViewport.addEventListener('scroll', syncViewportHeight);
}
window.addEventListener('resize', syncViewportHeight);
window.addEventListener('orientationchange', () => setTimeout(syncViewportHeight, 120));

window.addEventListener('keydown', (e) => {
  // F5 打开配置页面（仅 OP3 / OP4）；优先拦截浏览器刷新，O 为备用入口
  if (e.code === 'F5' || e.key === 'F5') {
    e.preventDefault();
    e.stopPropagation();
    if (uiMode === 'play' || uiMode === 'esc' || uiMode === 'debug') toggleDebug();
    return;
  }
  if (e.code === 'F11' || e.key === 'F11') {
    e.preventDefault();
    e.stopPropagation();
    try {
      if (!document.fullscreenElement) {
        const req = document.documentElement.requestFullscreen && document.documentElement.requestFullscreen();
        if (req && req.catch) req.catch(() => {});
      } else if (document.exitFullscreen) {
        document.exitFullscreen().catch(() => {});
      }
    } catch (_) {}
    return;
  }
  if (uiMode === 'chat' || uiMode === 'auth' || uiMode === 'offline' || uiMode === 'blocked') return;
  if (e.key === 'Escape') {
    e.preventDefault();
    if (uiMode === 'debug') enterGame();
    else if (uiMode === 'esc') enterGame();
    else if (uiMode === 'play' || uiMode === 'debug') openEsc();
    return;
  }
  if (e.key === 't' || e.key === 'T') {
    if (uiMode === 'play' || uiMode === 'esc' || uiMode === 'debug') {
      e.preventDefault();
      openChat();
    }
    return;
  }
  if (uiMode === 'play' && (e.key === 'o' || e.key === 'O')) {
    e.preventDefault();
    toggleDebug();
    return;
  }
  if (uiMode === 'play') keys[e.code] = true;
}, true);
window.addEventListener('keyup', (e) => { keys[e.code] = false; });
window.addEventListener('blur', () => { for (const k in keys) keys[k] = false; resetTouchInputs(); });

document.addEventListener('mousemove', (e) => {
  if (uiMode !== 'play' || document.pointerLockElement !== canvas) return;
  const s = 0.0022 * settings.sens;
  local.yaw += e.movementX * s;
  local.pitch = Math.max(-1.45, Math.min(1.45, local.pitch - e.movementY * s));
});

// 设置控件
el.fovRange.addEventListener('input', () => {
  settings.fov = Number(el.fovRange.value);
  el.fovValue.textContent = settings.fov + '°';
  saveSettings();
  updateStatusUI();
});
el.sensRange.addEventListener('input', () => {
  settings.sens = Number(el.sensRange.value);
  el.sensValue.textContent = settings.sens.toFixed(1) + 'x';
  saveSettings();
});
el.viewMode.addEventListener('change', () => {
  settings.thirdPerson = el.viewMode.value === 'third';
  saveSettings();
});
el.showNames.addEventListener('change', () => {
  settings.showNames = el.showNames.checked;
  saveSettings();
});
el.speedRange.addEventListener('input', () => {
  settings.speed = Number(el.speedRange.value);
  el.speedValue.textContent = settings.speed.toFixed(1) + ' 米/秒';
  saveSettings();
});
el.jumpRange.addEventListener('input', () => {
  settings.jump = Number(el.jumpRange.value);
  el.jumpValue.textContent = settings.jump.toFixed(1);
  saveSettings();
});
document.querySelectorAll('.presets button').forEach(btn => {
  btn.addEventListener('click', () => {
    settings.speed = Number(btn.dataset.speed);
    el.speedRange.value = settings.speed;
    el.speedValue.textContent = settings.speed.toFixed(1) + ' 米/秒';
    saveSettings();
  });
});

/* ========================= 名称标签 ========================= */
function getTag(id, name, color) {
  let node = tags.get(id);
  if (!node) {
    node = document.createElement('div');
    node.className = 'name-tag';
    const dot = document.createElement('span');
    dot.className = 'dot';
    const label = document.createElement('span');
    node.append(dot, label);
    el.names.appendChild(node);
    tags.set(id, node);
  }
  if (node.dataset.name !== name) {
    node.lastChild.textContent = name;
    node.dataset.name = name;
  }
  if (node.dataset.color !== color) {
    node.firstChild.style.background = color;
    node.dataset.color = color;
  }
  return node;
}
function updateNameTags(vp, eye, w, h) {
  const tagText = (name, level, mode) => {
    const badge = (level >= 2 ? `[OP${level}]` : '') + (mode === 'c' ? '[创]' : '');
    return badge + name;
  };
  const list = [];
  for (const r of remote.values()) list.push({ id: r.id, name: tagText(r.name, r.level, r.mode), color: r.color, x: r.rx, y: r.ry + 2.2, z: r.rz });
  if (settings.thirdPerson) list.push({ id: 'self', name: tagText(myName + ' (你)', myLevel, myMode), color: myColor, x: local.x, y: local.y + 2.2, z: local.z });

  const visible = new Set();
  const placed = [];
  if (settings.showNames) {
    for (const p of list) {
      const cx = vp[0]*p.x + vp[4]*p.y + vp[8]*p.z + vp[12];
      const cy = vp[1]*p.x + vp[5]*p.y + vp[9]*p.z + vp[13];
      const cz = vp[2]*p.x + vp[6]*p.y + vp[10]*p.z + vp[14];
      const cw = vp[3]*p.x + vp[7]*p.y + vp[11]*p.z + vp[15];
      if (cw <= 0.1) continue;
      const nx = cx / cw, ny = cy / cw, nz = cz / cw;
      if (nz < -1 || nz > 1 || Math.abs(nx) > 1.15 || Math.abs(ny) > 1.15) continue;
      const dist = Math.hypot(p.x - eye[0], p.y - eye[1], p.z - eye[2]);
      if (dist > 220) continue;
      let sx = (nx * 0.5 + 0.5) * w;
      let sy = (-ny * 0.5 + 0.5) * h;
      // 名称重叠时向上错开，避免遮挡对方的名字
      for (let attempt = 0; attempt < 5; attempt++) {
        const hit = placed.find(q => Math.abs(q.x - sx) < 105 && Math.abs(q.y - sy) < 26);
        if (!hit) break;
        sy = hit.y - 27;
      }
      placed.push({ x: sx, y: sy });
      const node = getTag(p.id, p.name, p.color);
      node.style.display = 'block';
      node.style.left = sx + 'px';
      node.style.top = sy + 'px';
      node.style.opacity = String(Math.max(0.28, 1 - dist / 260));
      visible.add(p.id);
    }
  }
  for (const [id, node] of tags.entries()) {
    if (!visible.has(id)) node.style.display = 'none';
  }
}

/* ========================= 主循环 ========================= */
let lastTime = performance.now();
let netAccum = 0, pingAccum = 0;

function resize() {
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const w = Math.floor(canvas.clientWidth * dpr);
  const h = Math.floor(canvas.clientHeight * dpr);
  if (canvas.width !== w || canvas.height !== h) {
    canvas.width = w;
    canvas.height = h;
  }
}

function frame(now) {
  const dt = Math.min(0.05, Math.max(0.001, (now - lastTime) / 1000));
  lastTime = now;
  frames++;
  if (now - fpsTime > 500) {
    fps = Math.round(frames * 1000 / (now - fpsTime));
    frames = 0;
    fpsTime = now;
    updateStatusUI();
  }

  // 本地移动（键盘 + 手机虚拟摇杆）
  if (uiMode === 'play') {
    const c = Math.cos(local.yaw), s = Math.sin(local.yaw);
    let mx = 0, mz = 0;
    if (keys['KeyW'] || keys['ArrowUp'])    { mx += s;  mz -= c; }
    if (keys['KeyS'] || keys['ArrowDown'])  { mx -= s;  mz += c; }
    if (keys['KeyD'] || keys['ArrowRight']) { mx += c;  mz += s; }
    if (keys['KeyA'] || keys['ArrowLeft'])  { mx -= c;  mz -= s; }
    if (joy.active) {
      // 摇杆向右 = right 方向，向上（-joy.y）= forward 方向，幅度控制速度
      mx += joy.x * c - joy.y * s;
      mz += joy.x * s + joy.y * c;
    }
    const len = Math.hypot(mx, mz);
    local.moving = len > 0.001;
    if (local.moving) {
      const boost = (keys['ShiftLeft'] || keys['ShiftRight']) ? 1.75 : 1;
      const analog = Math.min(1, len);
      const v = settings.speed * boost * analog * dt / Math.max(1, len);
      local.x += mx * v;
      local.z += mz * v;
    }
    // 创造模式连按两下跳跃切换飞行（jfr 禁止飞行时无效）
    const nowSpace = !!keys['Space'] || mobileJumpActive;
    const tapWindow = deviceMode === 'mobile' ? 420 : 320;
    if (nowSpace && !prevSpace) {
      if (myMode === 'c' && !jfr && now - lastSpaceTap < tapWindow) {
        flying = !flying;
        local.vy = 0;
        lastSpaceTap = 0;
        updateStatusUI();
      } else {
        lastSpaceTap = now;
      }
    }
    prevSpace = nowSpace;
    if (flying) {
      if (nowSpace) local.y += settings.speed * 1.4 * dt;
      if (keys['ShiftLeft'] || keys['ShiftRight'] || mobileDownActive) local.y -= settings.speed * 1.4 * dt;
      local.y = Math.max(0.25, Math.min(400, local.y));
      local.vy = 0;
      local.onGround = false;
    } else {
      if (nowSpace && local.onGround) {
        local.vy = settings.jump;
        local.onGround = false;
      }
    }
  } else {
    local.moving = false;
    prevSpace = false;
  }
  if (myMode !== 'c' || jfr) flying = false;
  if (!flying) {
    local.vy -= 18 * dt;
    local.y += local.vy * dt;
    if (local.y <= 0) { local.y = 0; local.vy = 0; local.onGround = true; }
  }

  // 远端插值
  const lerp = 1 - Math.exp(-dt * 14);
  for (const r of remote.values()) {
    r.rx += (r.tx - r.rx) * lerp;
    r.ry += (r.ty - r.ry) * lerp;
    r.rz += (r.tz - r.rz) * lerp;
    let d = r.tyaw - r.ryaw;
    while (d > Math.PI) d -= Math.PI * 2;
    while (d < -Math.PI) d += Math.PI * 2;
    r.ryaw += d * lerp;
    r.moving = r.tmoving && (now - r.lastUpdate < 400);
  }

  // 网络心跳与状态同步
  netAccum += dt;
  pingAccum += dt;
  if (connected && netAccum >= 0.05) {
    netAccum = 0;
    send({ type: 'move', x: +local.x.toFixed(2), y: +local.y.toFixed(2), z: +local.z.toFixed(2),
           yaw: +local.yaw.toFixed(3), pitch: +local.pitch.toFixed(3), moving: local.moving });
  }
  if (connected && pingAccum >= 3) {
    pingAccum = 0;
    pingSentAt = performance.now();
    send({ type: 'ping', t: pingSentAt });
  }

  // 渲染
  resize();
  const w = canvas.width, h = canvas.height;
  gl.viewport(0, 0, w, h);
  gl.clearColor(FOG_COLOR[0], FOG_COLOR[1], FOG_COLOR[2], 1);
  gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);

  const cp = Math.cos(local.pitch), sp = Math.sin(local.pitch);
  const fx = Math.sin(local.yaw) * cp, fy = sp, fz = -Math.cos(local.yaw) * cp;
  let eye;
  let viewYaw = local.yaw, viewPitch = local.pitch;
  if (settings.thirdPerson) {
    eye = [
      local.x - fx * 4.2,
      Math.max(0.45, local.y + 1.65 - fy * 4.2 + 0.55),
      local.z - fz * 4.2
    ];
    // 第三人称视角朝向角色
    const dx = local.x - eye[0], dy = (local.y + 1.45) - eye[1], dz = local.z - eye[2];
    viewYaw = Math.atan2(dx, -dz);
    viewPitch = Math.atan2(dy, Math.hypot(dx, dz));
  } else {
    eye = [local.x, local.y + 1.65, local.z];
  }

  const proj = mat4Perspective(settings.fov, w / Math.max(1, h), 0.1, 1000);
  const view = mat4View(eye, viewYaw, viewPitch);
  const vp = mat4Mul(proj, view);

  // 天空
  gl.disable(gl.DEPTH_TEST);
  gl.depthMask(false);
  gl.useProgram(skyProgram);
  gl.uniformMatrix4fv(skyLoc.uInvVP, false, mat4Invert(vp));
  gl.uniform3fv(skyLoc.uEye, eye);
  gl.bindBuffer(gl.ARRAY_BUFFER, skyVbo);
  gl.enableVertexAttribArray(skyLoc.aPos);
  gl.vertexAttribPointer(skyLoc.aPos, 2, gl.FLOAT, false, 0, 0);
  gl.drawArrays(gl.TRIANGLES, 0, 3);
  gl.disableVertexAttribArray(skyLoc.aPos);

  // 草方块地面
  gl.enable(gl.DEPTH_TEST);
  gl.depthMask(true);
  gl.enable(gl.CULL_FACE);
  gl.cullFace(gl.BACK);
  gl.useProgram(groundProgram);
  gl.uniformMatrix4fv(groundLoc.uVP, false, vp);
  gl.uniform3fv(groundLoc.uEye, eye);
  gl.uniform3fv(groundLoc.uFogColor, FOG_COLOR);
  gl.uniform1f(groundLoc.uFogStart, FOG_START);
  gl.uniform1f(groundLoc.uFogEnd, FOG_END);
  gl.activeTexture(gl.TEXTURE0);
  gl.bindTexture(gl.TEXTURE_2D, grassTexture);
  gl.uniform1i(groundLoc.uTex, 0);
  gl.bindBuffer(gl.ARRAY_BUFFER, groundVbo);
  gl.enableVertexAttribArray(groundLoc.aPos);
  gl.enableVertexAttribArray(groundLoc.aUv);
  gl.vertexAttribPointer(groundLoc.aPos, 3, gl.FLOAT, false, 32, 0);
  gl.vertexAttribPointer(groundLoc.aUv, 2, gl.FLOAT, false, 32, 24);
  gl.drawArrays(gl.TRIANGLES, 0, 6);
  gl.disableVertexAttribArray(groundLoc.aUv);

  // 方块云与角色
  gl.useProgram(objProgram);
  gl.uniformMatrix4fv(objLoc.uVP, false, vp);
  gl.uniform3fv(objLoc.uEye, eye);
  gl.uniform3fv(objLoc.uFogColor, FOG_COLOR);
  gl.uniform1f(objLoc.uFogStart, FOG_START);
  gl.uniform1f(objLoc.uFogEnd, FOG_END);
  gl.enableVertexAttribArray(objLoc.aPos);
  gl.enableVertexAttribArray(objLoc.aNormal);
  gl.uniform1i(objLoc.uMode, 0);

  for (const c of clouds) {
    drawBox([c.x, c.y, c.z], [c.w, 1.4, c.d], [1.35, 1.40, 1.45], 0, 0, 0, vp);
  }

  const time = now / 1000;
  for (const r of remote.values()) {
    drawAvatar({ id: r.id, color: r.color, rx: r.rx, ry: r.ry, rz: r.rz,
                 ryaw: r.ryaw, moving: r.moving }, time, vp);
  }
  if (settings.thirdPerson) {
    drawAvatar({ id: 'self', color: myColor, rx: local.x, ry: local.y, rz: local.z,
                 ryaw: local.yaw, moving: local.moving }, time, vp);
  }

  gl.disableVertexAttribArray(objLoc.aPos);
  gl.disableVertexAttribArray(objLoc.aNormal);

  updateNameTags(vp, eye, canvas.clientWidth, canvas.clientHeight);
  el.myCoords.textContent = `${local.x.toFixed(0)}, ${local.y.toFixed(0)}, ${local.z.toFixed(0)}`;
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
