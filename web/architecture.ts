import type * as Three from 'three';

const figure = document.querySelector<HTMLElement>('[data-architecture]')!;
const canvas = figure.querySelector('canvas')!;
const buttons = [...figure.querySelectorAll<HTMLButtonElement>('[data-node]')];
const detail = figure.querySelector<HTMLElement>('.architecture-detail')!;
const motion = matchMedia('(prefers-reduced-motion: reduce)');
let selected = 0;
let resetScene: (() => void) | undefined;
let initializing = false;

function select(index: number) {
  selected = index;
  buttons.forEach((button, i) => button.setAttribute('aria-pressed', String(index === i)));
  detail.textContent = buttons[index].dataset.description!;
}
buttons.forEach((button, index) => button.addEventListener('click', () => select(index)));

async function setup() {
  if (motion.matches || initializing || resetScene) return;
  initializing = true;
  try {
    const T = await import('three');
    if (motion.matches) return;
    const renderer = new T.WebGLRenderer({canvas, alpha:true, antialias:true});
    renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
    const world = new T.Scene();
    world.add(new T.HemisphereLight(0xdceaff, 0x2853ba, 2));
    const keyLight = new T.DirectionalLight(0xf6fbff, 2.5);
    keyLight.position.set(-3, 4, 5);
    world.add(keyLight);
    const camera = new T.PerspectiveCamera(35, 1, .1, 100);
    camera.position.set(0, 0, 6.8);
    const graph = new T.Group();
    world.add(graph);
    const positions = [
      [-2.1, .7, .12], [-.65, .55, 0], [1.55, 1.05, -.2],
      [1.7, -.05, .35], [.35, -.9, -.2], [-1.45, -.85, -.4],
    ].map(([x,y,z]) => new T.Vector3(x,y,z));
    const geometry = new T.IcosahedronGeometry(.23, 1);
    const nodes = positions.map((position, i) => {
      const material = new T.MeshStandardMaterial({color:i===0 ? 0xe3efff : 0x83a6ed, roughness:.35, metalness:.12});
      const mesh = new T.Mesh(geometry, material);
      mesh.position.copy(position);
      graph.add(mesh);
      return mesh;
    });
    const wire = new T.LineBasicMaterial({color:0x749aff, transparent:true, opacity:.55});
    const edges: Three.BufferGeometry[] = [];
    for (const [from,to] of [[0,1],[1,2],[1,3],[1,4],[5,2]]) {
      const curve = new T.QuadraticBezierCurve3(
        positions[from], positions[from].clone().lerp(positions[to], .5).add(new T.Vector3(0,.25,.25)), positions[to]
      );
      const edge = new T.BufferGeometry().setFromPoints(curve.getPoints(24));
      edges.push(edge);
      graph.add(new T.Line(edge, wire));
    }
    const labels = [...figure.querySelectorAll<HTMLElement>('.node-labels span')];
    const projected = new T.Vector3();
    const ray = new T.Raycaster();
    const pointer = new T.Vector2();
    const tilt = new T.Vector2();
    const move = (event: PointerEvent) => {
      const box = canvas.getBoundingClientRect();
      pointer.set((event.clientX-box.left)/box.width*2-1, 1-(event.clientY-box.top)/box.height*2);
      tilt.copy(pointer);
    };
    const leave = () => tilt.set(0,0);
    const activate = (event: PointerEvent) => {
      move(event);
      ray.setFromCamera(pointer,camera);
      const hit = ray.intersectObjects(nodes)[0];
      if (hit) select(nodes.indexOf(hit.object as typeof nodes[number]));
    };
    let visible = false;
    let frame = 0;
    const draw = (now:number) => {
      graph.rotation.y += (.1 + tilt.x*.22 + Math.sin(now/2100)*.085 - graph.rotation.y)*.07;
      graph.rotation.x += (.13 - tilt.y*.12 - graph.rotation.x)*.07;
      nodes.forEach((node,i) => {
        node.rotation.y = now/2500 + i;
        node.scale.setScalar(i===selected ? 1.48+Math.sin(now/380)*.08 : 1);
        node.material.color.setHex(i===selected ? 0xeeffff : 0x7499e5);
      });
      renderer.render(world,camera);
      nodes.forEach((node,i) => {
        node.getWorldPosition(projected).project(camera);
        labels[i].style.left = (50 + projected.x*50) + '%';
        labels[i].style.top = (50 - projected.y*50) + '%';
        labels[i].classList.toggle('active', i===selected);
      });
      frame = requestAnimationFrame(draw);
    };
    function update() {
      cancelAnimationFrame(frame);
      if (visible && !document.hidden) frame = requestAnimationFrame(draw);
    }
    const resize = new ResizeObserver(() => {
      const {width,height} = canvas.getBoundingClientRect();
      if (!width || !height) return;
      renderer.setSize(width,height,false);
      camera.aspect = width/height;
      camera.position.z = camera.aspect < 1.5 ? 8.3 : 6.8;
      camera.updateProjectionMatrix();
    });
    const observer = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      update();
    });
    resize.observe(canvas);
    observer.observe(figure);
    canvas.addEventListener('pointermove',move);
    canvas.addEventListener('pointerleave',leave);
    canvas.addEventListener('pointerup',activate);
    document.addEventListener('visibilitychange',update);
    resetScene = () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      resize.disconnect();
      canvas.removeEventListener('pointermove',move);
      canvas.removeEventListener('pointerleave',leave);
      canvas.removeEventListener('pointerup',activate);
      document.removeEventListener('visibilitychange',update);
      geometry.dispose();
      edges.forEach(edge => edge.dispose());
      nodes.forEach(node => node.material.dispose());
      wire.dispose();
      renderer.dispose();
      figure.classList.remove('scene-ready');
      resetScene = undefined;
    };
    canvas.addEventListener('webglcontextlost', () => resetScene?.(), {once:true});
    figure.classList.add('scene-ready');
  } catch {
    figure.classList.remove('scene-ready');
  } finally {
    initializing = false;
  }
}
motion.addEventListener('change', () => motion.matches ? resetScene?.() : void setup());
window.addEventListener('pagehide', () => resetScene?.());
window.addEventListener('pageshow', () => void setup());
if ('requestIdleCallback' in window) requestIdleCallback(() => void setup(), {timeout:1200});
else setTimeout(() => void setup(), 300);
