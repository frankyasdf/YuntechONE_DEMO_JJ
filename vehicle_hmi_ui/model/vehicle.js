/* Display-only adapter. app.js remains the sole owner of state and commands. */
(() => {
  'use strict';
  let release = null, retry = 0, delay = 5000, compact = false;
  function launch() {
    retry = 0;
    release = mount(compact, () => {
      release = null;
      compact = true;
      console.warn('[ONE] GPU retry in ' + delay / 1000 + 's');
      retry = setTimeout(launch, delay);
      delay = Math.min(delay * 2, 60000);
    }, () => {delay = 5000;});
  }
  window.setVehicleModelEnabled = (enabled, lowMemory = false) => {
    if (enabled) {
      if (!release && !retry) {
        compact = lowMemory;
        launch();
      }
    } else {
      clearTimeout(retry);
      retry = 0;
      if (release) release('記憶體不足，暫停 3D', false);
      release = null;
    }
  };
  // The standalone HTML also works outside the managed Qt display.
  if (!new URLSearchParams(location.search).has('display')) window.setVehicleModelEnabled(true);
})();

// The front and rear panels use opposite horizontal axes on ONE-views.png.
// Illuminate the lens pixels on the actual mesh so depth and perspective follow it.
function lightPanel(shader, front, levels) {
  shader.uniforms.lamp = levels;
  const lens = front ? `
    float y = abs(sheet.y - 729.);
    float lens = (1. - smoothstep(39., 49., abs(x - 196.))) *
                 (1. - smoothstep(7., 14., y));
    float beam = lamp.x * (1. - turn * smoothstep(180.,200.,x));
    outgoingLight += vec3(.72,.94,1.) * beam * lens * (.45 + 1.3 * exp(-y*y*.06));`
    : `
    float y = abs(sheet.y - 678.);
    float lens = (1. - smoothstep(236., 249., x)) *
                 (1. - smoothstep(10., 18., y));
    outgoingLight += vec3(1.,.012,.004) * lamp.y * lens *
                     (.35 + .8 * smoothstep(165.,185.,x) + .65 * exp(-y*y*.05));`;
  shader.fragmentShader = 'uniform vec4 lamp;\n' + shader.fragmentShader.replace(
    '#include <output_fragment>', `
    vec2 sheet = vUv * vec2(1536., 1024.);
    float side = ${front ? 'sheet.x - 420.' : '1126. - sheet.x'};
    float turn = side < 0. ? lamp.z : lamp.w;
    float x = abs(side);
    ${lens}
    outgoingLight += vec3(1.8,.48,.008) * turn * lens * smoothstep(180.,200.,x);
    #include <output_fragment>`);
}

// Two soft pools of headlight on the ground, rendered in vehicle coordinates.
function headlightSpill(scene, levels) {
  const material = new THREE.ShaderMaterial({
    uniforms: {lamp: levels}, transparent: true, depthWrite: false,
    blending: THREE.AdditiveBlending,
    vertexShader: `
      varying vec2 point;
      void main(){
        point = position.xy;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.);
      }`,
    fragmentShader: `
      uniform vec4 lamp;
      varying vec2 point;
      void main(){
        float d = 1.2 - point.x;
        float across = (abs(point.y) - .60) / (.13 + .25*d);
        float fade = 1. - smoothstep(0., lamp.x > 1. ? 2.4 : 1.42, d);
        float power = exp(-across*across) * fade * smoothstep(0.,.22,d);
        gl_FragColor = vec4(.72,.9,1.,power * lamp.x * .37);
      }`
  });
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(2.4, 3.6), material);
  mesh.rotation.x = -Math.PI/2;
  mesh.position.set(-3.38, .015, 0);
  scene.add(mesh);
  return mesh;
}

function mount(compact, onFailure, onReady) {
  'use strict';
  const stage = document.getElementById('car-stage');
  const canvas = document.createElement('canvas');
  canvas.id = 'one-model';
  canvas.setAttribute('aria-label', 'YunTech ONE 3D 車體，可拖曳旋轉');
  const T = window.THREE;
  let failed = false, renderer, gl;
  let disconnect = () => {};
  const requests = new Set();
  function fallback(reason, retry = true) {
    if (failed) return;
    failed = true;
    disconnect();
    for (const req of requests) req.abort();
    canvas.remove();
    stage.classList.remove('model-active');
    if (renderer) {
      renderer.dispose();
      renderer = null;
    }
    if (gl && !gl.isContextLost()) gl.getExtension('WEBGL_lose_context')?.loseContext();
    gl = null;
    console.warn('[ONE] 使用原版車圖', String(reason));
    if (retry) onFailure();
  }
  function load(name) {
    return new Promise((resolve, reject) => {
      const request = new XMLHttpRequest();
      request.open('GET', 'model/' + name);
      request.responseType = 'arraybuffer';
      request.timeout = 15000;
      request.ontimeout = () => reject(Error(name + ' timeout'));
      requests.add(request);
      request.onloadend = () => requests.delete(request);
      request.onabort = () => reject(Error('aborted'));
      request.onload = () => request.response && request.response.byteLength && request.status < 400
        ? resolve(request.response) : reject(Error(name));
      request.onerror = () => reject(Error(name));
      request.send();
    });
  }
  async function start() {
    gl = canvas.getContext('webgl2', {
      alpha: true, antialias: !compact, failIfMajorPerformanceCaveat: true,
      powerPreference: 'high-performance'
    });
    const debug = gl && gl.getExtension('WEBGL_debug_renderer_info');
    const gpu = debug && gl.getParameter(debug.UNMASKED_RENDERER_WEBGL);
    if (!gpu || !/nvidia|tegra|nvgpu/i.test(gpu) || /swiftshader|llvmpipe|software/i.test(gpu)) {
      return fallback(gpu || '未偵測到 Orin WebGL 2');
    }
    canvas.dataset.renderer = gpu;
    console.info('[ONE] WebGL 2 ' + gpu);
    canvas.addEventListener('webglcontextlost', () => fallback('WebGL context lost'));
    const [bytes, hdr] = await Promise.all([load('ONE.glb'), compact ? null : load('studio.hdr')]);
    if (failed) return;
    const model = await new Promise((resolve, reject) =>
      new T.GLTFLoader().parse(bytes, '', resolve, reject));
    if (failed) return;
    renderer = new T.WebGLRenderer({canvas, context: gl, alpha: true, antialias: !compact});
    renderer.outputEncoding = T.sRGBEncoding;
    renderer.toneMapping = T.ACESFilmicToneMapping;
    renderer.toneMappingExposure = .95;
    const scene = new T.Scene();
    const camera = new T.PerspectiveCamera(24, 1, .1, 60);
    if (hdr) {
      const env = new T.RGBELoader().parse(hdr);
      const tex = new T.DataTexture(env.data, env.width, env.height, T.RGBAFormat, env.type);
      tex.flipY = true;
      tex.minFilter = tex.magFilter = T.LinearFilter;
      tex.mapping = T.EquirectangularReflectionMapping;
      tex.needsUpdate = true;
      scene.environment = tex;
    }
    scene.add(new T.HemisphereLight(0xe2faff, 0x698396, compact ? .38 : .25));
    for (const [x,y,z,intensity] of [[-4,5,3,.41],[2,3,-4,.56],[2,1,4,.18]]) {
      const light = new T.DirectionalLight(0xffffff, intensity);
      light.position.set(x,y,z);
      scene.add(light);
    }
    const panes = [0,1,2,3].map(i => model.scene.getObjectByName('Pane' + i));
    if (!panes.every(p => p && p.isMesh)) throw Error('缺少車窗網格');
    const roof = {value: 0};
    // Headlights, tail/brake lights, left and right indicators.
    const lamps = {value: new T.Vector4(0,0,0,0)};
    const spill = headlightSpill(scene, lamps);
    const groups = new Map();
    model.scene.updateMatrixWorld(true);
    model.scene.traverse(obj => {
      if (!obj.isMesh) return;
      const m = obj.material;
      if (!groups.has(m)) {
        groups.set(m, []);
        m.envMapIntensity = .075;
        if (m.map) {
          m.map.anisotropy = Math.min(4, renderer.capabilities.getMaxAnisotropy());
          m.toneMapped = false;
          m.metalness = .05;
          m.roughness = m.name === 'Wheel face' ? .29 : .38;
          m.envMapIntensity = .055;
          m.emissiveMap = m.map;
          m.emissive.setScalar(m.name === 'Jade hood' ? .46 : .62);
          if (['Side glass','Windshield','Carbon'].includes(m.name)) {
            m.metalness = .32;
            m.roughness = .32;
            m.envMapIntensity = .043;
            m.emissive.setScalar(.42);
          }
          const isRoof = m.name === 'Carbon';
          const isPanel = m.name === 'Front fascia' || m.name === 'Rear fascia';
          m.customProgramCacheKey = () => isPanel ? m.name : isRoof ? 'roof' : 'body';
          m.onBeforeCompile = shader => {
            shader.fragmentShader = shader.fragmentShader.replace('#include <output_fragment>',
              'outgoingLight=min(outgoingLight,diffuseColor.rgb*1.22+vec3(.023));\n#include <output_fragment>');
            if (isPanel) lightPanel(shader, m.name === 'Front fascia', lamps);
            if (!isRoof) return;
            shader.uniforms.roofOpen = roof;
            shader.vertexShader = 'varying vec3 localPos;\n' + shader.vertexShader.replace(
              '#include <begin_vertex>', '#include <begin_vertex>\nlocalPos=position;');
            shader.fragmentShader = 'varying vec3 localPos; uniform float roofOpen;\n' +
              shader.fragmentShader.replace('#include <clipping_planes_fragment>',
                'if(roofOpen>.5 && abs(localPos.z)<.52 && localPos.x>-.11 && localPos.x<.7) discard;');
          };
        }
      }
      if (panes.includes(obj)) return;
      const geo = obj.geometry;
      for (const key of Object.keys(geo.attributes)) {
        if (!['position','normal','uv'].includes(key)) geo.deleteAttribute(key);
      }
      geo.applyMatrix4(obj.matrixWorld);
      groups.get(m).push(geo);
    });
    // One static draw per finish, plus four independently translating panes.
    for (const [material, geometry] of groups) {
      if (!geometry.length) continue;
      const merged = T.BufferGeometryUtils.mergeBufferGeometries(geometry);
      if (!merged) throw Error('車體幾何合併失敗');
      scene.add(new T.Mesh(merged, material));
    }
    panes.forEach(p => scene.attach(p));
    groups.clear();
    stage.append(canvas);
    animate(scene, camera, renderer, panes, roof, lamps, spill);
  }

  function animate(scene, camera, renderer, panes, roof, lamps, spill) {
    const top = Math.PI / 2;
    const has = name => stage.classList.contains(name);
    const doors = ['frontLeft','frontRight','rearLeft','rearRight'];
    const doorOpen = () => doors.some(key => stage.dataset[key] === 'open');
    const target = () => [0,1,2,3].map(i => i && (stage.dataset.windows || '')[i] === '1' ? 1 : 0);
    let destination = target(), current = destination.slice(), from = current.slice();
    let yaw = -.84, pitch = .44, drag = null, moving = false, started = 0;
    let raf = 0, visible = false, reported = '';
    let blinkTimer = 0, signal = '', signalStart = 0, flashStart = null;
    function report(mode) {
      if (mode === reported) return;
      reported = mode;
      console.info('[ONE] ' + mode + ' renderer=' + canvas.dataset.renderer);
    }
    let w = 0, h = 0;
    const invalidate = () => {
      if (!failed && !raf) raf = requestAnimationFrame(render);
    };
    function updateLamps() {
      clearTimeout(blinkTimer);
      const now = performance.now();
      const nextSignal = has('signal-left') ? 'left' : has('signal-right') ? 'right' : '';
      if (nextSignal !== signal) {
        signal = nextSignal;
        signalStart = now;
      }
      if (!has('headlight-flash')) flashStart = null;
      else if (flashStart === null) flashStart = now;
      const elapsed = flashStart === null ? Infinity : now - flashStart;
      const flash = elapsed < 1000 && elapsed % 200 < 100;
      const blink = (now - signalStart) % 1000 < 500;
      const head = flash || has('lights-high') ? 1.6 : has('lights-low') ? .85 : 0;
      lamps.value.set(head, has('lights-brake') ? 1.6 : has('lights-driving') ? .48 : 0,
                      Number(blink && signal === 'left'), Number(blink && signal === 'right'));
      spill.visible = head > 0;
      // Wake only at a blink edge, never spin a continuous idle animation.
      const delay = Math.min(signal ? 500 - (now - signalStart) % 500 : Infinity,
                             elapsed < 1000 ? 100 - elapsed % 100 : Infinity);
      if (visible && Number.isFinite(delay)) {
        blinkTimer = setTimeout(() => {updateLamps(); invalidate();}, Math.ceil(delay));
      }
    }
    function sync() {
      if (failed) return;
      const next = target();
      const changed = next.some((n,i) => n !== destination[i]);
      if (changed) {
        from = current.slice();
        destination = next;
        started = performance.now() + 280;
        moving = true;
      }
      // Only pointer input owns the camera, including during window travel.
      roof.value = has('sunroof-open') ? 1 : 0;
      // The original HMI owns the 16 door combinations.
      visible = !doorOpen() || has('detail-view');
      updateLamps();
      if (!visible) {
        drag = null;
        stage.classList.remove('model-active');
        report('PNG door-open');
      }
      invalidate();
    }
    function render(t) {
      raf = 0;
      if (failed || !visible) return;
      try {
        if (moving) {
          const u = Math.max(0,Math.min(1,(t-started)/2350));
          const travel = u*u*(3-2*u);
          current = destination.map((end,i) => from[i] + (end-from[i])*travel);
          moving = u < 1;
        }
        panes.forEach((p,i) => {
          p.position.y = -.505*current[i];
          p.position.z = (i%2 ? -1 : 1)*.036*current[i];
        });
        if (w !== stage.clientWidth || h !== stage.clientHeight) {
          w = stage.clientWidth; h = stage.clientHeight;
          if (!w || !h) return;
          const scale = Math.min(window.devicePixelRatio || 1, (compact ? 720 : 960)/Math.max(w,h));
          renderer.setSize(Math.round(w*scale),Math.round(h*scale),false);
          camera.aspect = w/h;
          camera.updateProjectionMatrix();
        }
        // Fit the body for both the portrait overhead view and the side view.
        const a = Math.abs(Math.sin(yaw)), b = Math.abs(Math.cos(yaw));
        const side = Math.sin(pitch), flat = Math.cos(pitch);
        const spanX = 4.8*b + 2.1*a;
        const spanY = (4.8*a + 2.1*b)*side + 1.6*flat;
        const d = 2.55*Math.max(spanX/camera.aspect,spanY) + .8*flat;
        camera.position.set(d*flat*Math.sin(yaw), .75 + d*side, d*flat*Math.cos(yaw));
        camera.up.set(-Math.sin(yaw)*side, flat, -Math.cos(yaw)*side);
        camera.lookAt(0,.75,0);
        renderer.render(scene,camera);
        if (gl.isContextLost()) return fallback('WebGL context lost');
        stage.classList.add('model-active');
        if (!reported.startsWith('GPU')) onReady();
        report(moving ? 'GPU window' : 'GPU 3D');
        if (moving) invalidate();
      } catch (err) { fallback(err); }
    }
    canvas.onpointerdown = e => {
      if (!visible || !e.isPrimary) return;
      canvas.setPointerCapture(e.pointerId);
      drag = e;
    };
    canvas.onpointermove = e => {
      if (!drag || e.pointerId !== drag.pointerId) return;
      yaw -= (e.clientX-drag.clientX)*6/w;
      pitch = Math.max(.03, Math.min(top, pitch+(e.clientY-drag.clientY)*3/h));
      drag = e;
      invalidate();
    };
    canvas.onlostpointercapture = () => {drag = null;};
    const resize = new ResizeObserver(invalidate);
    resize.observe(stage);
    // Ignore our own presentation classes. No polling and no rendering when idle.
    let signature = '';
    function observe() {
      const key = [...stage.classList].filter(s=>!s.startsWith('model-')).join(' ') +
        JSON.stringify(stage.dataset);
      if (key === signature) return;
      signature = key;
      sync();
    }
    const changes = new MutationObserver(observe);
    changes.observe(stage,{attributes:true});
    disconnect = () => {
      clearTimeout(blinkTimer);
      resize.disconnect();
      changes.disconnect();
      if (raf) cancelAnimationFrame(raf);
      scene.traverse(obj => {
        if (obj.isMesh) {
          obj.geometry.dispose();
          obj.material.map?.dispose();
          obj.material.dispose();
        }
      });
      scene.environment?.dispose();
      scene.clear();
      disconnect = () => {};
    };
    observe();
  }
  Promise.resolve().then(() => {if (!failed) return start();}).catch(fallback);
  return fallback;
}
