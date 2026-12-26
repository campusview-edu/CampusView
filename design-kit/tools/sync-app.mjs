// 키트의 읽기·보정·배치 코드와 프롬프트를 본체가 쓰는 파일 하나(app/web/ai-school.js)로 묶습니다. 원본은 키트이고 그 파일은 결과물입니다.
//   node design-kit/tools/sync-app.mjs          쓰기
//   node design-kit/tools/sync-app.mjs --check  원본과 같은지만 확인
import fs from 'node:fs'; import path from 'node:path'; import { fileURLToPath } from 'node:url';
const kit = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..'), read = f => fs.readFileSync(path.join(kit, f), 'utf8').replace(/\r\n/g, '\n');
const file = path.join(kit, '../app/web/ai-school.js'), md = read('PROMPT.md');
const prompt = md.slice(md.indexOf('\n---\n') + 5, md.indexOf('## 만들 학교')).trim() + '\n\n## 만들 학교\n(여기에 학교 이름, 건물, 층별 실 이름을 적거나 도면을 첨부하세요)\n';
const part = f => `const ${f} = (() => {\n${read(`engine/${f}.js`).replace(/^import \{([^}]*)\} from '\.\/(\w+)\.js';$/gm, 'const {$1} = $2;').replace(/^export /gm, '')}return { ${[...read(`engine/${f}.js`).matchAll(/^export (?:const|function) (\w+)/gm)].map(m => m[1]).concat(f === 'spec' ? ['ROOF', 'floorName'] : []).join(', ')} };\n})();\n`;
const text = `// 자동 생성: node design-kit/tools/sync-app.mjs — 직접 고치지 마세요. 원본은 design-kit/engine 과 design-kit/PROMPT.md 입니다.\n'use strict';\nwindow.CampusAISchool = (() => {\n${['route', 'spec', 'layout', 'campus'].map(part).join('')}return { toCampus: campus.toCampus, linkRoute: route.linkRoute, PROMPT: ${JSON.stringify(prompt)} };\n})();\n`;
if (process.argv.includes('--check')) { if (!fs.existsSync(file) || fs.readFileSync(file, 'utf8').replace(/\r\n/g, '\n') !== text) { console.error('app/web/ai-school.js가 원본과 다릅니다. sync-app.mjs를 실행하세요.'); process.exit(1); } console.log('같음'); } else { fs.writeFileSync(file, text); console.log('씀:', file, text.length); }
