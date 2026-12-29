/** Small stand-ins for the web pages that models make, in the colours of one of them. */
const LOOKS = [
  { sky: "#f6c79a", far: "#e58f6b", road: "#54375c", ink: "#2b1d38", bird: "#fff6ea", beak: "#f08a24", lamp: "#c3532f" },
  { sky: "#bfe3ea", far: "#5fa8a5", road: "#20474f", ink: "#12292e", bird: "#ffffff", beak: "#f4b32a", lamp: "#2f3538" },
  { sky: "#1c2140", far: "#3a3f78", road: "#0c0f22", ink: "#e9e4ff", bird: "#d8dcff", beak: "#ff8f6b", lamp: "#d9cbb0" },
];

const wheel = (x: number, ink: string) => `<g transform="translate(${x} 640)"><g class="turn">
  <circle r="104" fill="none" stroke="${ink}" stroke-width="11"/>
  ${[0, 30, 60, 90, 120, 150].map((angle) => `<path d="M-100 0H100" stroke="${ink}" stroke-width="2.5" transform="rotate(${angle})"/>`).join("")}</g></g>`;

const pelican = ({ sky, far, road, ink, bird, beak }: typeof LOOKS[number]) => `
<style>.turn{animation:turn 1.6s linear infinite}@keyframes turn{to{transform:rotate(360deg)}}
.ride{animation:ride .8s ease-in-out infinite alternate}@keyframes ride{to{transform:translateY(-7px)}}svg{display:block;width:100vw;height:100vh}</style>
<svg viewBox="0 0 1440 900" preserveAspectRatio="xMidYMid slice"><path fill="${sky}" d="M0 0H1440V900H0z"/><circle cx="1090" cy="230" r="96" fill="${bird}" opacity=".7"/>
<path fill="${far}" d="M0 620q220-190 430-60t430-70t580 60V900H0z"/><path fill="${road}" d="M0 742H1440V900H0z"/>
${wheel(520, ink)}${wheel(900, ink)}<path d="M520 640L640 470H830L900 640M640 470L700 640L830 470M700 640H520M830 470L812 410H862" fill="none" stroke="${beak}" stroke-width="13" stroke-linejoin="round"/>
<g class="ride"><path d="M690 420L742 540L716 640" fill="none" stroke="${beak}" stroke-width="13" stroke-linejoin="round"/>
<path fill="${bird}" d="M500 330q90-110 230-70q60 18 74 74q-20 110-150 116q-90 0-154-120z"/><path d="M752 330q64-20 50-96t-6-92" fill="none" stroke="${bird}" stroke-width="50" stroke-linecap="round"/>
<circle cx="806" cy="140" r="43" fill="${bird}"/><path fill="${beak}" d="M838 118L1050 176L850 178z"/><path fill="${beak}" opacity=".72" d="M846 178H1042q-60 86-126 70q-62-14-70-70z"/><circle cx="820" cy="130" r="7" fill="${road}"/></g></svg>`;

const landing = ({ sky, far, ink, lamp }: typeof LOOKS[number]) => `
<style>body{background:${sky};color:${ink};font:20px/1.7 system-ui,sans-serif}main{display:grid;grid-template-columns:1fr 1fr;min-height:100vh;align-items:center;padding:0 8vw;box-sizing:border-box}
h1{font-size:clamp(64px,10vw,150px);line-height:1;margin:0}button{font:inherit;padding:12px 30px;border:0;border-radius:99px;background:${ink};color:${sky}}svg{width:100%;max-height:82vh}
@media(max-width:700px){main{grid-template-columns:1fr;padding:32px 24px}svg{max-height:52vh}}</style>
<main><section><h1>晚灯</h1><p>跟着太阳走的台灯。正午 6500 K，入夜 1800 K。</p><button>899 元 · 3 月 1 日发货</button></section>
<svg viewBox="0 0 500 640"><path fill="${far}" opacity=".5" d="M120 190L20 640H420L300 190z"/><path fill="${lamp}" d="M110 190L150 80H260L310 190z"/>
<path d="M205 80L400 190L330 590" fill="none" stroke="${lamp}" stroke-width="16" stroke-linejoin="round"/><path fill="${lamp}" d="M230 590H430V622H230z"/></svg></main>`;

export function samplePage(family: string, look: number) {
  const page = (family === "pelican" ? pelican : landing)(LOOKS[look % LOOKS.length]);
  return `data:text/html;charset=utf-8,${encodeURIComponent(`<!doctype html><meta name="viewport" content="width=device-width"><style>body{margin:0}</style>${page}`)}`;
}
