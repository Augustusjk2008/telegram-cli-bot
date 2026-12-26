import type { Temper } from "./actor";
import type { GirlId, Look } from "./girl";
import type { P } from "./geo";
import { HalfPuppet, type Arms, type HalfSketch } from "./half";
import type { Art } from "./mesh";
import { kit, Puppet, type Sketch } from "./puppet";
import kitPicture from "./art/kit.webp";
import claudeArt from "./art/claude.json";
import claudeHalfArt from "./art/claude-half.json";
import claudeHalfPicture from "./art/claude-half.webp";
import codexArt from "./art/codex.json";
import codexPicture from "./art/codex.webp";
import opencodeArt from "./art/opencode.json";
import opencodePicture from "./art/opencode.webp";
import deepseekArt from "./art/deepseek.json";
import deepseekPicture from "./art/deepseek.webp";
import antigravityArt from "./art/antigravity.json";
import antigravityPicture from "./art/antigravity.webp";

/*
 * The five girls: where their joints lie in their paintings, what only they have, and how they move.
 * The girl of Claude is a half figure; of the small one only the size of the things is left that fly about her.
 * Points are pixels of the large paintings (see DESIGN.md); the tools that cut them use the same ones.
 */

export type { GirlId };
const art = (data: unknown) => data as Art;

const CLAUDE: Sketch = {
  art: art(claudeArt), floor: [510, 1476], face: [0, 0], waist: [527, 946],
  arms: { near: [[437, 792], [390, 912], [306, 1046]], far: [[590, 792], [624, 912], [694, 1045]] },
  legs: { near: [[452, 1090], [428, 1220], [410, 1356]], far: [[576, 1090], [578, 1220], [578, 1356]] },
  skirt: { top: [451, 605], hem: [303, 705], y: [946, 1240] },
  falls: [
    [[228, 560], [196, 700], [168, 860], [160, 1000], [190, 1130]],
    [[310, 560], [292, 750], [250, 910], [244, 1060], [290, 1205]],
    [[440, 560], [450, 760], [425, 900], [420, 1060], [470, 1215]],
    [[590, 560], [590, 760], [575, 900], [580, 1060], [540, 1190]],
    [[712, 560], [732, 700], [750, 860], [735, 1000], [680, 1110]],
  ],
  locks: [
    [[398, 478], [368, 560], [370, 640], [396, 720], [416, 800], [402, 890], [362, 1010]],
    [[712, 505], [742, 590], [736, 660], [716, 720], [736, 800], [756, 870], [736, 950], [698, 1016]],
  ],
  extras: [
    { part: "ribbon", depth: 4, on: 3, line: [[744, 440], [744, 475], [746, 515]], soft: 118, cloth: true },
    { part: "ornament", depth: 4, on: 3, line: [[745, 385]], moves: "spin" },
  ],
};

/** Her arms begin at her shoulders, wherever they lead. */
const [NEAR, FAR]: [P, P] = [[380, 470], [715, 470]];
/** So deep behind the edge of the desk she sits while her hands lie on it. */
const DESK = 832;
/** The sheet in her hands; what is written on it depends on what she reads. */
const SHEET: Arms = {
  desk: DESK, near: [NEAR, [270, 752], [472, 752], [516, 726]], far: [FAR, [825, 734], [759, 698], [741, 646]],
  grip: { at: [634, 622], round: [[528, 514], [717, 492], [740, 731], [550, 751]] },
};
const CLAUDE_HALF: HalfSketch = {
  art: claudeHalfArt as unknown as HalfSketch["art"], unit: 8.447, origin: [545, 772], ink: "#2b1210", brow: "#a5482a",
  head: [548, 220], neck: [530, 368], ball: [115, 135, 105], waist: [545, 690], hem: 625,
  falls: [
    [[370, 240], [345, 360], [299, 500], [282, 660], [258, 820], [240, 930]],
    [[420, 240], [405, 380], [361, 540], [315, 680], [295, 820], [280, 930]],
    [[530, 240], [525, 400], [510, 560], [490, 700], [470, 830], [450, 930]],
    [[640, 240], [645, 380], [680, 520], [720, 660], [765, 800], [785, 930]],
    [[690, 240], [700, 380], [720, 500], [785, 650], [808, 790], [830, 930]],
  ],
  locks: [
    [[445, 260], [455, 400], [455, 500], [435, 590], [425, 690], [450, 790]],
    [[632, 250], [622, 350], [645, 440], [690, 530], [712, 640], [690, 760]],
  ],
  pendants: [
    { part: "earring", on: 1, line: [[450, 272], [450, 305], [450, 340]], soft: 150, damp: 3 },
    { part: "bow", on: -1, line: [[405, 185], [392, 290], [365, 385]], soft: 110 },
  ],
  flower: { part: "flower", on: 3 },
  arms: {
    hang: { desk: DESK, free: true, near: [NEAR, [320, 790], [270, 1060], [235, 1160]], far: [FAR, [770, 790], [840, 1060], [885, 1160]] },
    type: { desk: DESK, near: [NEAR, [240, 748], [400, 790], [483, 780]], far: [FAR, [822, 742], [668, 786], [612, 782]] },
    fold: { desk: DESK, near: [NEAR, [272, 738], [460, 778], [548, 784]], far: [FAR, [820, 734], [655, 780], [548, 792]] },
    chin: { desk: DESK, near: [NEAR, [400, 795], [500, 480], [538, 375]], far: [FAR, [820, 790], [590, 792], [490, 800]] },
    palm: { desk: DESK, near: [NEAR, [264, 735], [456, 776], [548, 778]], far: [FAR, [765, 740], [850, 562], [893, 488]] },
    fist: { desk: DESK, near: [NEAR, [276, 748], [452, 784], [556, 780]], far: [FAR, [752, 790], [749, 559], [755, 448]] },
    sleep: { desk: 770, still: true, near: [NEAR, [290, 720], [543, 684], [666, 640]], far: [FAR, [796, 734], [490, 748], [252, 756]] },
    tea: {
      desk: DESK, near: [NEAR, [300, 790], [460, 655], [482, 556]], far: [FAR, [800, 785], [613, 655], [628, 550]],
      grip: { at: [557, 540], round: [[495, 478], [508, 462], [606, 462], [619, 478], [612, 596], [590, 610], [524, 610], [502, 596]] },
    },
    book: {
      desk: DESK, near: [NEAR, [222, 758], [395, 778], [464, 772]], far: [FAR, [842, 760], [764, 758], [716, 716]],
      grip: { at: [562, 690], round: [[402, 574], [418, 561], [562, 606], [695, 552], [720, 559], [715, 768], [598, 812], [562, 818], [512, 800], [428, 770]] },
    },
    code: SHEET, answer: SHEET,
  },
};

const CODEX: Sketch = {
  art: art(codexArt), floor: [512, 1474], face: [17, 0], waist: [545, 975], skin: [1.012, 1.054, 1.071], lash: "#2a1c2e", brow: "#7d72a8",
  arms: { near: [[440, 826], [392, 930], [327, 1047]], far: [[622, 850], [665, 940], [726, 1046]] },
  legs: { near: [[440, 1100], [425, 1235], [406, 1352]], far: [[557, 1108], [560, 1235], [571, 1352]] },
  skirt: { top: [455, 610], hem: [303, 741], y: [972, 1255] },
  falls: [
    [[285, 560], [262, 700], [205, 850], [190, 980], [230, 1080]],
    [[375, 560], [340, 720], [290, 880], [285, 1010], [330, 1140]],
    [[500, 560], [500, 720], [490, 880], [480, 1020], [490, 1160]],
    [[650, 560], [660, 720], [700, 880], [690, 1020], [640, 1150]],
    [[750, 560], [755, 700], [800, 840], [815, 950], [770, 1080]],
  ],
  locks: [
    [[428, 490], [383, 540], [373, 620], [388, 700], [413, 780], [436, 860], [433, 920], [403, 980]],
    [[690, 410], [740, 470], [755, 550], [738, 640], [725, 720], [745, 800], [770, 870], [765, 950], [730, 1040]],
  ],
  extras: [
    { part: "tail", depth: 0, on: "body", line: [[405, 1100], [355, 1150], [285, 1163], [205, 1150], [130, 1108], [80, 1066], [45, 1040]], soft: 130, damp: 4, moves: "wag", much: 0.13 },
    { part: "hornF", depth: 3, on: 4, line: [[706, 345]] },
    { part: "hornN", depth: 4, on: 4, line: [[408, 350]] },
    { part: "curl", depth: 4, on: 4, line: [[553, 246], [572, 205], [560, 165], [515, 143], [470, 158], [460, 172]], soft: 260, damp: 5 },
  ],
};

const OPENCODE: Sketch = {
  art: art(opencodeArt), floor: [517, 1480], face: [17, 28], waist: [545, 1000], skin: [1.004, 1.031, 1.048], lash: "#17141a", brow: "#1b1a20", earless: true,
  arms: { near: [[456, 822], [405, 930], [334, 1054]], far: [[626, 848], [672, 945], [728, 1055]] },
  legs: { near: [[455, 1110], [440, 1235], [417, 1360]], far: [[568, 1110], [573, 1235], [579, 1360]] },
  skirt: { top: [445, 605], hem: [318, 708], y: [995, 1250] },
  falls: [
    [[285, 590], [265, 740], [225, 890], [205, 1020], [230, 1150]],
    [[370, 590], [360, 760], [330, 920], [315, 1060], [330, 1215]],
    [[520, 590], [520, 760], [520, 920], [520, 1080], [525, 1255]],
    [[680, 590], [690, 760], [700, 920], [710, 1060], [670, 1215]],
    [[765, 590], [775, 740], [800, 890], [805, 1010], [780, 1130]],
  ],
  locks: [
    [[428, 500], [398, 580], [392, 680], [402, 780], [412, 880], [410, 960], [400, 1040]],
    [[715, 540], [740, 640], [735, 760], [737, 880], [740, 1000], [730, 1130]],
  ],
  extras: [
    { part: "bracketN", depth: 4, on: 5, line: [[395, 355]] },
    { part: "bracketF", depth: 4, on: 5, line: [[690, 355]] },
  ],
};

const DEEPSEEK: Sketch = {
  art: art(deepseekArt), floor: [527, 1474], face: [30, 58], waist: [562, 958], skin: [1.008, 1.036, 1.052], lash: "#141428", brow: "#27306e", earless: true,
  arms: { near: [[478, 842], [420, 940], [378, 1048]], far: [[638, 852], [678, 945], [729, 1041]] },
  legs: { near: [[485, 1100], [470, 1240], [449, 1376]], far: [[597, 1100], [598, 1240], [598, 1376]] },
  skirt: { top: [500, 625], hem: [318, 762], y: [955, 1270] },
  falls: [
    [[285, 640], [255, 760], [215, 850], [225, 930]],
    [[370, 640], [340, 770], [300, 880], [290, 960], [330, 1030]],
    [[500, 640], [480, 780], [480, 880], [480, 970], [470, 1040]],
    [[640, 640], [630, 780], [650, 880], [640, 960], [620, 1030]],
    [[740, 640], [760, 760], [790, 850], [780, 930]],
  ],
  locks: [
    [[455, 580], [395, 660], [385, 750], [410, 840], [435, 900], [415, 960]],
    [[675, 440], [755, 530], [770, 630], [755, 720], [775, 810], [795, 880], [780, 940], [755, 980]],
  ],
  extras: [
    { part: "tail", depth: 0, on: "body", line: [[428, 1062], [370, 1085], [300, 1092], [235, 1065], [185, 1010], [158, 945], [145, 880], [125, 830]], soft: 105, damp: 3, moves: "wag", much: 0.2 },
    { part: "finF", depth: 1, on: -1, line: [[690, 600]], moves: "ear", much: 0.1, side: 1 },
    { part: "finN", depth: 2, on: 1, line: [[370, 600]], moves: "ear", much: 0.1, side: -1 },
    { part: "curl", depth: 4, on: 3, line: [[563, 278], [553, 235], [520, 212], [480, 215], [440, 250]], soft: 220, damp: 3.6 },
  ],
};

const ANTIGRAVITY: Sketch = {
  art: art(antigravityArt), floor: [530, 1466], face: [24, 48], waist: [560, 988], skin: [1.008, 1.009, 1.052], lash: "#1a1026", brow: "#3b3184", earless: true,
  arms: { near: [[480, 818], [453, 924], [401, 1046]], far: [[627, 822], [662, 928], [706, 1047]] },
  legs: { near: [[452, 1096], [436, 1230], [431, 1346]], far: [[587, 1096], [581, 1230], [586, 1344]] },
  skirt: { top: [470, 618], hem: [344, 723], y: [990, 1200] },
  // Two tails, and between them only the short hair of the nape.
  falls: [
    [[245, 550], [208, 650], [235, 760], [192, 870], [188, 960], [240, 1055]],
    [[335, 550], [345, 660], [385, 770], [396, 860], [350, 950], [330, 1035]],
    [[520, 550], [520, 610], [520, 670], [520, 730]],
    [[695, 550], [680, 660], [640, 770], [628, 860], [672, 950], [690, 1035]],
    [[755, 550], [820, 650], [795, 760], [842, 870], [850, 960], [790, 1055]],
  ],
  locks: [
    [[420, 545], [420, 620], [426, 700], [442, 760], [462, 815], [472, 860], [455, 910], [441, 945], [450, 982]],
    [[738, 590], [732, 660], [728, 720], [712, 780], [684, 830], [676, 880], [695, 925], [708, 950], [701, 978]],
  ],
  extras: [
    {
      part: "tail", depth: 0, on: "body", soft: 60, damp: 2, moves: "wag", much: 0.24,
      line: [[299, 1090], [235, 1080], [186, 1040], [160, 992], [156, 949], [173, 900], [192, 860], [193, 825], [170, 798], [135, 800], [112, 830]],
      grown: [[430, 1080], [335, 1102], [245, 1088], [182, 1040], [152, 975], [158, 910], [186, 865], [193, 825], [170, 798], [135, 800], [112, 830]],
    },
    { part: "earF", depth: 3, on: 2, line: [[662, 440]], moves: "ear", much: 0.13, side: 1 },
    { part: "earN", depth: 3, on: 2, line: [[420, 415]], moves: "ear", much: 0.13, side: -1 },
    { part: "curl", depth: 4, on: 4, line: [[583, 333], [592, 300], [578, 278], [545, 267], [520, 278], [507, 300]], soft: 130, damp: 2.4 },
  ],
};

const sketches: Record<GirlId, Sketch> = { claude: CLAUDE, codex: CODEX, opencode: OPENCODE, deepseek: DEEPSEEK, antigravity: ANTIGRAVITY };
const pictureSources: Record<GirlId, string> = { claude: claudeHalfPicture, codex: codexPicture, opencode: opencodePicture, deepseek: deepseekPicture, antigravity: antigravityPicture };

/** The dark line round her, and how her hair behaves. */
const HAIR: Record<GirlId, { ink: string; stiff: number; damp: number }> = {
  claude: { ink: "#4a1f14", stiff: 62, damp: 3.2 },
  codex: { ink: "#2f2752", stiff: 70, damp: 3.6 },
  opencode: { ink: "#0d0f13", stiff: 90, damp: 5 },
  deepseek: { ink: "#16204f", stiff: 66, damp: 2.6 },
  antigravity: { ink: "#2a2158", stiff: 34, damp: 2.2 },
};

export const TEMPERS: Record<GirlId, Temper> = {
  claude: { speed: 2.5, settle: 0.95, walk: 54, bob: 0.8 },
  codex: { speed: 4.4, settle: 1, walk: 76, bob: 0.45 },
  antigravity: { speed: 1.7, settle: 0.72, walk: 64, bob: 0, float: 8 },
  deepseek: { speed: 3.1, settle: 0.42, walk: 64, bob: 2.6 },
  opencode: { speed: 5, settle: 1, walk: 60, bob: 0.4, beat: 8 },
};

/** Where there is room over her head, beside horns and ears. */
const OVERHEAD: Record<GirlId, P> = { claude: [13, -31], codex: [0, -36], opencode: [0, -29], deepseek: [13, -37], antigravity: [0, -36] };

const looks = new Map<GirlId, Look>();
/** The girl of a CLI. */
export function lookOf(id: GirlId): Look {
  let look = looks.get(id);
  if (!look) {
    const half = id === "claude" ? new HalfPuppet(CLAUDE_HALF) : undefined;
    looks.set(id, look = { id, puppet: new Puppet(sketches[id]), half, ...HAIR[id], pictures: [half?.sketch.art ?? sketches[id].art, kit], pictureSources: [pictureSources[id], kitPicture], above: OVERHEAD[id] });
  }
  return look;
}
