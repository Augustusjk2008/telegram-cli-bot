import type { Figure } from "./figure";
import { Girl, type Look } from "./girl";
import { Half } from "./half";

/** Somebody of this look, however she is built. */
export const figureOf = (look: Look): Figure => look.half ? new Half(look) : new Girl(look);
