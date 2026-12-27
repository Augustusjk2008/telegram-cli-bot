import type { P } from "./geo";
import type { GirlId } from "./girl";
import type { Arms, HalfSketch } from "./half";
import antigravityArt from "./art/antigravity-half.json";
import antigravityPicture from "./art/antigravity-half.webp";
import claudeArt from "./art/claude-half.json";
import claudePicture from "./art/claude-half.webp";
import codexArt from "./art/codex-half.json";
import codexPicture from "./art/codex-half.webp";
import deepseekArt from "./art/deepseek-half.json";
import deepseekPicture from "./art/deepseek-half.webp";
import opencodeArt from "./art/opencode-half.json";
import opencodePicture from "./art/opencode-half.webp";

/*
 * The half figures: where the joints of each one lie in her painting, how her hair falls and what only she wears.
 * All of them were painted over Claude's, so they share her seat, her head and her eyes; points are pixels of her picture.
 */

/** Her arms begin at her shoulders, wherever they lead. */
const [NEAR, FAR]: [P, P] = [[380, 470], [715, 470]];
/** So deep behind the edge of the desk she sits while her hands lie on it. */
const DESK = 832;
/** The sheet in her hands; what is written on it depends on what she reads. */
const SHEET: Arms = {
  desk: DESK, near: [NEAR, [270, 752], [472, 752], [516, 726]], far: [FAR, [825, 734], [759, 698], [741, 646]],
  grip: { at: [634, 622], round: [[528, 514], [717, 492], [740, 731], [550, 751]] },
};
const CLAUDE: HalfSketch = {
  art: claudeArt as unknown as HalfSketch["art"], unit: 8.447, origin: [545, 772], ink: "#2b1210", brow: "#a5482a",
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
  worn: [
    { part: "earring", where: "under", on: 1, line: [[450, 272], [450, 305], [450, 340]], soft: 150, damp: 3 },
    { part: "bow", where: "over", on: -1, line: [[405, 185], [392, 290], [365, 385]], soft: 110 },
    { part: "flower", where: "over", on: 3 },
  ],
  arms: {
    hang: { desk: DESK, free: true, near: [NEAR, [320, 790], [270, 1060], [235, 1160]], far: [FAR, [770, 790], [840, 1060], [885, 1160]] },
    type: { desk: DESK, near: [NEAR, [240, 748], [400, 790], [483, 780]], far: [FAR, [822, 742], [668, 786], [612, 782]] },
    fold: { desk: DESK, joined: true, near: [NEAR, [272, 738], [460, 778], [548, 784]], far: [FAR, [820, 734], [655, 780], [548, 792]] },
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

/** The arms of the others are one skeleton in four kinds of sleeves. */
const HELD: Arms = {
  desk: DESK, near: [NEAR, [296, 740], [461, 740], [531, 722]], far: [FAR, [825, 716], [763, 687], [731, 640]],
  grip: { at: [634, 622], round: [[524, 512], [720, 489], [742, 732], [550, 753]] },
};
const ARMS: HalfSketch["arms"] = {
  hang: { desk: DESK, free: true, near: [NEAR, [335, 650], [270, 900], [235, 1000]], far: [FAR, [742, 650], [820, 900], [860, 1000]] },
  type: { desk: DESK, near: [NEAR, [266, 715], [402, 786], [525, 803]], far: [FAR, [825, 709], [713, 786], [607, 803]] },
  fold: { desk: DESK, joined: true, near: [NEAR, [278, 715], [431, 780], [560, 762]], far: [FAR, [813, 715], [672, 786], [525, 815]] },
  chin: { desk: DESK, near: [NEAR, [335, 735], [482, 486], [531, 380]], far: [FAR, [831, 722], [590, 780], [466, 798]] },
  palm: { desk: DESK, near: [NEAR, [278, 727], [457, 797], [596, 809]], far: [FAR, [800, 745], [876, 603], [931, 509]] },
  fist: { desk: DESK, near: [NEAR, [278, 734], [460, 785], [596, 793]], far: [FAR, [775, 740], [764, 569], [772, 446]] },
  sleep: { desk: 770, still: true, near: [NEAR, [290, 720], [545, 669], [666, 645]], far: [FAR, [796, 710], [496, 737], [440, 750]] },
  tea: {
    desk: DESK, near: [NEAR, [296, 734], [443, 658], [484, 552]], far: [FAR, [802, 734], [660, 658], [619, 552]],
    grip: { at: [557, 540], round: [[495, 478], [508, 462], [606, 462], [619, 478], [612, 596], [590, 610], [524, 610], [502, 596]] },
  },
  book: {
    desk: DESK, near: [NEAR, [243, 739], [390, 784], [490, 781]], far: [FAR, [831, 734], [786, 739], [725, 698]],
    grip: { at: [562, 690], round: [[398, 572], [418, 557], [562, 604], [695, 548], [722, 556], [717, 770], [598, 812], [562, 818], [512, 804], [428, 775]] },
  },
  code: HELD, answer: HELD,
};
/** How her arms give way when she drinks depends on her sleeves. */
const drinking = (...rise: NonNullable<Arms["rise"]>): HalfSketch["arms"] => ({ ...ARMS, tea: { ...ARMS.tea, rise } });
/** What all of them have from Claude's picture. */
const SHARED = { unit: 8.447, origin: [545, 772], head: [548, 220], neck: [530, 368], ball: [115, 135, 105], waist: [545, 690] } satisfies Partial<HalfSketch>;

const CODEX: HalfSketch = {
  ...SHARED, art: codexArt as unknown as HalfSketch["art"], arms: drinking(0.55, 585, 690, 0.7), ink: "#2a1c2e", painted: true, brow: "#a097b2", hem: 585,
  falls: [
    [[385, 240], [351, 370], [331, 500], [310, 620], [289, 760], [261, 900]],
    [[440, 240], [428, 380], [425, 520], [411, 650], [401, 780], [376, 900]],
    [[540, 240], [540, 400], [530, 560], [520, 700], [515, 830], [510, 930]],
    [[640, 240], [655, 380], [690, 520], [725, 650], [760, 780], [785, 900]],
    [[690, 240], [715, 370], [760, 500], [800, 620], [850, 760], [885, 900]],
  ],
  locks: [
    [[462, 255], [475, 360], [455, 460], [440, 560], [448, 660], [440, 780]],
    [[662, 260], [655, 350], [690, 450], [700, 550], [700, 640], [692, 730]],
  ],
  worn: [
    { part: "wingN", where: "behind" }, { part: "wingF", where: "behind" },
    { part: "ear", where: "over", on: -1 },
    { part: "tassel", where: "over", on: 2, line: [[432, 194], [432, 260], [432, 337]], soft: 150, damp: 3 },
    { part: "knot", where: "over", on: 3 },
  ],
};

const DEEPSEEK: HalfSketch = {
  ...SHARED, art: deepseekArt as unknown as HalfSketch["art"], arms: drinking(0.55, 590, 690, 0.57), ink: "#2a1822", painted: true, brow: "#33428c", hem: 590,
  falls: [
    [[395, 250], [349, 360], [298, 480], [271, 610], [282, 750], [297, 900]],
    [[450, 250], [433, 380], [405, 510], [399, 640], [412, 770], [412, 900]],
    [[540, 250], [540, 400], [530, 560], [520, 700], [510, 830], [505, 930]],
    [[640, 250], [667, 380], [709, 510], [735, 640], [751, 770], [756, 900]],
    [[695, 250], [738, 360], [785, 480], [826, 610], [857, 750], [851, 900]],
  ],
  locks: [
    [[467, 270], [458, 330], [475, 385], [500, 430], [505, 480], [500, 530]],
    [[650, 272], [652, 330], [636, 380], [638, 430], [668, 462], [672, 508]],
  ],
  worn: [
    { part: "tail", where: "back", line: [[668, 825], [678, 737], [716, 675], [771, 624], [795, 554], [805, 495], [813, 428]], soft: 90 },
    { part: "finN", where: "under", on: -1, line: [[440, 272], [400, 292], [360, 310], [322, 318], [285, 322]], soft: 130 },
    { part: "finF", where: "under", on: -1, line: [[636, 238], [680, 254], [720, 268], [758, 278]], soft: 130 },
    { part: "bow", where: "over", on: 0 },
  ],
};

const OPENCODE: HalfSketch = {
  ...SHARED, art: opencodeArt as unknown as HalfSketch["art"], arms: drinking(0.32, 640, 700, 0.8), ink: "#141216", brow: "#4a444c", hem: 596, bare: [470, 655],
  falls: [
    [[392, 250], [374, 360], [346, 480], [313, 620], [261, 770], [206, 910]],
    [[450, 250], [443, 380], [434, 510], [411, 650], [371, 780], [326, 910]],
    [[540, 250], [540, 400], [535, 560], [525, 700], [515, 830], [510, 930]],
    [[635, 250], [645, 380], [668, 510], [700, 650], [745, 780], [780, 910]],
    [[680, 250], [695, 360], [725, 480], [765, 620], [830, 770], [885, 910]],
  ],
  locks: [
    [[466, 274], [476, 362], [467, 482], [455, 602], [458, 698], [500, 818]],
    [[655, 278], [670, 354], [696, 468], [711, 582], [709, 658], [684, 719]],
  ],
  worn: [{ part: "hornF", where: "under", on: -1, steady: [650, 165] }, { part: "hornN", where: "over", on: 1, steady: [415, 180] }],
};

const ANTIGRAVITY: HalfSketch = {
  ...SHARED, art: antigravityArt as unknown as HalfSketch["art"], arms: drinking(0.75, 606, 770, 0.6), ink: "#1a1026", painted: true, brow: "#4a48a0", hem: 606,
  falls: [
    [[395, 240], [340, 370], [326, 500], [318, 630], [324, 770], [290, 900]],
    [[450, 240], [417, 380], [425, 520], [437, 660], [440, 790], [410, 910]],
    [[540, 240], [540, 400], [530, 560], [520, 700], [510, 830], [505, 930]],
    [[640, 240], [669, 380], [694, 520], [721, 660], [743, 790], [763, 910]],
    [[690, 240], [735, 370], [772, 500], [811, 630], [833, 770], [853, 900]],
  ],
  locks: [
    [[487, 289], [490, 350], [500, 410], [487, 465], [457, 520], [460, 580], [462, 640], [443, 706]],
    [[634, 284], [643, 344], [670, 400], [694, 455], [684, 510], [679, 560], [688, 600], [677, 644]],
  ],
  worn: [
    { part: "tail", where: "back", line: [[674, 1052], [674, 952], [744, 852], [824, 722], [804, 602], [734, 512], [754, 442], [834, 422], [844, 512]], soft: 70 },
    { part: "chains", where: "over", on: 3, line: [[425, 195], [425, 250], [425, 310]], soft: 150, damp: 3 },
    { part: "star", where: "over", on: 3 },
  ],
};

export const HALVES: Partial<Record<GirlId, { sketch: HalfSketch; picture: string }>> = {
  claude: { sketch: CLAUDE, picture: claudePicture }, codex: { sketch: CODEX, picture: codexPicture }, deepseek: { sketch: DEEPSEEK, picture: deepseekPicture },
  opencode: { sketch: OPENCODE, picture: opencodePicture }, antigravity: { sketch: ANTIGRAVITY, picture: antigravityPicture },
};
