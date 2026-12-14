/** Regenerates shared/ume_look_vectors.json from the TypeScript reference look.
 *  Run only when the look intentionally changes (then bump LOOK_VERSION):
 *    npx tsx scripts/gen-look-vectors.ts */
import { writeFileSync } from 'node:fs';
import { resolve } from 'node:path';

import { BASE_LOOK, LOOK_VERSION, lookPixel } from '../src/camera/look';
import { PARAM_SETS, PIXELS } from '../tests/lookCases';

const round = (v: number) => Math.round(v * 1e6) / 1e6;
const out = {
  version: LOOK_VERSION,
  base: BASE_LOOK,
  cases: PARAM_SETS.map(({ name, params }) => ({
    name,
    params,
    pixels: PIXELS.map((px) => ({ in: px, out: lookPixel(px[0], px[1], px[2], params).map(round) })),
  })),
};
writeFileSync(resolve(__dirname, '../../shared/ume_look_vectors.json'), JSON.stringify(out) + '\n');
console.log('wrote', out.cases.length, 'cases');
