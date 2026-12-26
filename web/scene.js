// Nine strands of light, one for each query. They start apart on the left. On the right, strands
// whose queries got the same result run together, others go their own way, and a failed one ends.
const COUNT = 9;

const VERTEX = "attribute vec2 at; void main() { gl_Position = vec4(at, 0.0, 1.0); }";
const FRAGMENT = `
precision highp float;
uniform vec2 size;
uniform float time, middle, unit;
uniform vec4 strand[${COUNT}];  // Height on the left, height on the right, warmth, ended.

float grain(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }

void main() {
  float x = gl_FragCoord.x / size.x;
  float y = (gl_FragCoord.y - middle) / unit;
  float together = smoothstep(0.16, 0.74, x);
  vec3 color = vec3(0.0);
  for (int i = 0; i < ${COUNT}; i++) {
    vec4 s = strand[i];
    float n = float(i);
    float wave = sin(x * 5.0 + time * 0.30 + n * 1.7) * 0.13 + sin(x * 11.0 - time * 0.21 + n * 2.9) * 0.035;
    float center = mix(s.x, s.y, together) + wave * (1.0 - together * 0.86);
    float turn = x * 6.5 + n * 0.9 + time * 0.16;
    float fold = cos(turn);
    float width = mix(0.150, 0.062, together) * (0.22 + 0.78 * abs(fold));
    float d = (y - center) / width;
    float alive = 1.0 - s.w * smoothstep(0.52, 0.66, x);
    float body = smoothstep(1.0, 0.90, abs(d)) * alive;

    // Satin: a soft band of light that slides across the strand as it turns, over fine threads.
    float light = pow(max(0.0, 1.0 - abs(d - fold * 0.75) * 0.72), 3.0);
    float threads = 0.72 + 0.28 * cos(d * 26.0 * abs(fold) + n);
    vec3 cool = mix(vec3(0.62, 0.70, 0.86), vec3(0.32, 0.52, 1.0), 0.25 + 0.55 * together);
    vec3 tint = mix(cool, vec3(1.0, 0.50, 0.20), s.z * (0.25 + 0.75 * together));
    vec3 shade = tint * (0.035 + 0.62 * light * threads) + vec3(0.9, 0.95, 1.0) * pow(light, 5.0) * 0.50;
    shade *= 0.55 + 0.60 * together;
    color = mix(color, shade, body);
    color += tint * exp(-abs(y - center) * 9.0) * 0.035 * alive * (0.4 + together);
  }
  color *= smoothstep(0.0, 0.10, x) * (1.0 - 0.75 * smoothstep(0.90, 1.0, x));
  color += (grain(gl_FragCoord.xy) - 0.5) / 255.0;
  color = clamp(color, 0.0, 1.0);
  gl_FragColor = vec4(color, min(1.0, 1.6 * max(color.r, max(color.g, color.b))));
}`;

const fan = (i, reach) => (reach * (2 * i)) / (COUNT - 1) - reach;

// Each pose gives every strand [left, right, warmth, ended].
export const poses = {
  one: () => Array.from({ length: COUNT }, (_, i) => [fan(i, 0.06), fan(i, 0.06), 0, 0]),
  // Behind the question box: low on the left, to stay clear of the headline.
  idle: () => Array.from({ length: COUNT }, (_, i) => (i === 1 ? [-0.95, -0.42, 1, 0] : [fan(i, 0.72) - 0.34, fan(i, 0.09), 0, 0])),
  apart: () => Array.from({ length: COUNT }, (_, i) => [fan(i, 0.12), fan(i, 0.92), 0, 0]),
  // `groups` holds the result of each query, 0 for the most common one and null for a failure.
  votes(groups) {
    const names = groups.map((group, i) => group ?? `failed ${i}`);
    const others = [...new Set(names.filter((name) => name !== 0))];
    return names.map((name, i) => {
      const nth = names.slice(0, i).filter((other) => other === name).length;
      const lane = others.indexOf(name);
      const right = name === 0 ? fan(nth, 0.09) : (lane % 2 ? -1 : 1) * (0.3 + 0.17 * Math.floor(lane / 2)) + 0.03 * nth;
      return [fan(i, 0.92), right, name === 0 ? 0 : 1, groups[i] === null ? 1 : 0];
    });
  },
};

// Draw in `canvas`, around the vertical middle of `anchor` if it is given. Returns a function that
// changes the pose. Without WebGL the canvas stays empty, and the page says the same in text.
export function startScene(canvas, pose, { anchor = canvas, reach = 0.42 } = {}) {
  const gl = canvas.getContext("webgl", { premultipliedAlpha: true, antialias: false, powerPreference: "low-power" });
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  if (!gl) return () => {};
  const program = gl.createProgram();
  for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return () => {};
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const corner = gl.getAttribLocation(program, "at");
  gl.enableVertexAttribArray(corner);
  gl.vertexAttribPointer(corner, 2, gl.FLOAT, false, 0, 0);
  const place = (name) => gl.getUniformLocation(program, name);
  const at = { size: place("size"), time: place("time"), middle: place("middle"), unit: place("unit"), strand: place("strand") };

  let target = pose.flat();
  const now = Float32Array.from(target);
  let last = 0;
  let waiting = 0;
  let visible = true;

  function draw(ms) {
    waiting = 0;
    const passed = Math.min(100, ms - last);
    if (!still.matches && passed < 30) return next(); // About 30 pictures a second is enough.
    last = ms;
    const scale = Math.min(1.5, devicePixelRatio || 1);
    const box = canvas.getBoundingClientRect();
    const width = Math.round(box.width * scale);
    const height = Math.round(box.height * scale);
    if (!width || !height) return next();
    if (canvas.width !== width || canvas.height !== height) Object.assign(canvas, { width, height });
    const ease = still.matches ? 1 : 1 - Math.exp(-passed / 380);
    target.forEach((value, i) => (now[i] += (value - now[i]) * ease));
    const other = anchor.getBoundingClientRect();
    gl.viewport(0, 0, width, height);
    gl.uniform2f(at.size, width, height);
    gl.uniform1f(at.time, still.matches ? 8 : ms / 1000);
    gl.uniform1f(at.middle, (box.bottom - (other.top + other.bottom) / 2) * scale);
    gl.uniform1f(at.unit, Math.max(60 * scale, height * reach));
    gl.uniform4fv(at.strand, now);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    if (!still.matches) next();
  }
  function next() {
    if (visible && !waiting && canvas.isConnected) waiting = requestAnimationFrame(draw);
  }
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    next();
  }).observe(canvas);
  new ResizeObserver(next).observe(canvas);
  return (changed) => {
    target = changed.flat();
    next();
  };
}
