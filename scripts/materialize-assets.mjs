// أصول ثنائية (خط Cairo WOFF2 وصورة OG) محفوظة base64 نصيًا في
// assets-src وتُفك قبل البناء إلى public/ — النشر عبر push-files
// نصي فقط، والملفات المولدة متجاهلة في git.
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
const assets = [
  ['assets-src/cairo-arabic.woff2.b64', 'public/fonts/cairo-arabic.woff2'],
  ['assets-src/cairo-latin.woff2.b64', 'public/fonts/cairo-latin.woff2'],
  ['assets-src/og-image.png.b64', 'public/og-image.png'],
]
for (const [src, dst] of assets) {
  mkdirSync(dst.split('/').slice(0, -1).join('/'), { recursive: true })
  writeFileSync(dst, Buffer.from(readFileSync(src, 'utf8'), 'base64'))
}
