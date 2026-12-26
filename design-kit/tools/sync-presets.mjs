// 저장소의 샘플 학교(schools/sample/presets)를 키트가 읽는 파일로 옮깁니다. 원본은 한 곳뿐이고 engine/presets.js는 결과물입니다.
//   node design-kit/tools/sync-presets.mjs          쓰기
//   node design-kit/tools/sync-presets.mjs --check  원본과 같은지만 확인
import fs from 'node:fs'; import path from 'node:path'; import { fileURLToPath } from 'node:url';
const kit = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..'), root = path.join(kit, '../schools/sample/presets'), read = f => fs.readFileSync(f, 'utf8');
const extra = JSON.parse(read(path.join(kit, 'schools/sample-design.json'))), out = { showcase: JSON.parse(read(path.join(kit, 'schools/showcase.json'))) };
for (const k of ['a', 'b', 'c']) {
  const seed = JSON.parse(read(path.join(root, k, 'seed.json'))).structure, js = read(path.join(root, k, 'school.js')), school = JSON.parse(js.slice(js.indexOf('{'), js.lastIndexOf('}') + 1));
  out[k] = { name: school.name, design: extra[k].design, site: seed.site, buildings: seed.buildings.map(({ fill, ...b }) => ({ ...b, ...extra[k].buildings[b.id] })), connections: seed.connections, facilities: seed.facilities, rooms: school.rooms };
}
const text = `// 자동 생성: node design-kit/tools/sync-presets.mjs — 직접 고치지 마세요.\nexport default ${JSON.stringify(out, null, 1)};\n`, file = path.join(kit, 'engine/presets.js');
if (process.argv.includes('--check')) { if (read(file).replace(/\r\n/g, '\n') !== text) { console.error('engine/presets.js가 원본과 다릅니다. sync-presets.mjs를 실행하세요.'); process.exit(1); } console.log('같음'); } else { fs.writeFileSync(file, text); console.log('씀:', file); }
