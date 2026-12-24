// Shared clean-document printing for medical pages.
//
// The app pages used to call window.print() on the whole SPA page, so the
// print preview contained the site header, menus, buttons and the floating
// chat (or, with a visibility trick, mostly blank pages). Instead we build
// a standalone A4 document from the already-fetched data of the signed-in
// user, mount it in #print-root, and hide the entire app body while
// printing. On screen #print-root is never visible.

const STYLE_ID = 'sahty-print-document-style'
const ROOT_ID = 'print-root'
const BODY_CLASS = 'printing-document'

export function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

const PRINT_CSS = `
#${ROOT_ID} { display: none; }
@media print {
  @page { size: A4; margin: 16mm 14mm 18mm 14mm;
    @bottom-center { content: "صحتي — sahty-platform.vercel.app · صفحة " counter(page) " من " counter(pages);
      font-family: Tahoma, Arial, sans-serif; font-size: 9.5px; color: #6b7280; } }
  body.${BODY_CLASS} > *:not(#${ROOT_ID}) { display: none !important; }
  body.${BODY_CLASS} { background: #fff !important; }
  #${ROOT_ID} {
    display: block !important;
    color: #111827;
    font-family: 'Segoe UI', Tahoma, Arial, sans-serif;
    font-size: 12.5px;
    line-height: 1.55;
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
  }
  #${ROOT_ID} .pd-header {
    display: flex; justify-content: space-between; align-items: flex-start;
    gap: 16px; border-bottom: 3px solid #2563eb; padding-bottom: 12px; margin-bottom: 16px;
    background: linear-gradient(135deg, #0f2444 0%, #2563eb 100%);
    color: #fff; border-radius: 12px; padding: 16px 18px;
  }
  #${ROOT_ID} .pd-brand { display: flex; align-items: center; gap: 10px; }
  #${ROOT_ID} .pd-logo { width: 52px; height: 52px; border-radius: 13px; background: #fff; }
  #${ROOT_ID} .pd-brand-name { font-size: 22px; font-weight: 800; line-height: 1.1; }
  #${ROOT_ID} .pd-brand-tag { color: #bfdbfe; font-size: 11px; margin-top: 2px; }
  #${ROOT_ID} .pd-title { font-size: 19px; font-weight: 700; margin: 0; }
  #${ROOT_ID} .pd-subtitle { color: #dbeafe; font-size: 12.5px; margin: 4px 0 0; font-weight: 600; }
  #${ROOT_ID} .pd-issued { color: #bfdbfe; font-size: 11px; margin-top: 6px; }
  #${ROOT_ID} .pd-qr { text-align: center; }
  #${ROOT_ID} .pd-qr img { width: 84px; height: 84px; border: 1px solid #e5e7eb; border-radius: 8px; }
  #${ROOT_ID} .pd-qr p { color: #6b7280; font-size: 10px; margin: 3px 0 0; }
  #${ROOT_ID} .pd-section { margin-bottom: 16px; }
  #${ROOT_ID} .pd-section-title {
    font-size: 14px; font-weight: 700; color: #1e40af;
    border-bottom: 1.5px solid #bfdbfe; padding-bottom: 5px; margin: 0 0 9px;
    break-after: avoid-page;
  }
  #${ROOT_ID} .pd-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
  #${ROOT_ID} .pd-field { background: #f8fafc; border: 1px solid #eef2f7; border-radius: 8px; padding: 7px 10px; }
  #${ROOT_ID} .pd-field-label { color: #6b7280; font-size: 10.5px; }
  #${ROOT_ID} .pd-field-value { font-weight: 600; margin-top: 1px; overflow-wrap: anywhere; }
  #${ROOT_ID} table { width: 100%; border-collapse: collapse; }
  #${ROOT_ID} thead { display: table-header-group; }
  #${ROOT_ID} tr { break-inside: avoid; }
  #${ROOT_ID} th {
    background: #eff6ff; color: #1e40af; font-size: 11px; font-weight: 700;
    text-align: start; padding: 6px 8px; border-bottom: 1.5px solid #bfdbfe;
  }
  #${ROOT_ID} td { padding: 6px 8px; border-bottom: 1px solid #eef2f7; vertical-align: top; overflow-wrap: anywhere; }
  #${ROOT_ID} td.pd-center, #${ROOT_ID} th.pd-center { text-align: center; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
  #${ROOT_ID} table.pd-nowrap th, #${ROOT_ID} table.pd-nowrap td { white-space: nowrap; font-size: 10.5px; padding: 5px 6px; }
  #${ROOT_ID} td.pd-date { background: #f1f5f9; color: #111827; font-size: 13.5px; font-weight: 800; border-top: 3px solid #2563eb; white-space: nowrap; }
  #${ROOT_ID} td.pd-group-row { background: #eff6ff; color: #0f2444; font-size: 13.5px; font-weight: 800;
    border-top: 2.5px solid #2563eb; padding: 7px 8px; }
  #${ROOT_ID} .pd-item { border: 1px solid #eef2f7; border-radius: 8px; padding: 8px 11px; margin-bottom: 7px; break-inside: avoid; }
  #${ROOT_ID} .pd-item-head { display: flex; justify-content: space-between; gap: 12px; }
  #${ROOT_ID} .pd-item-title { font-weight: 600; }
  #${ROOT_ID} .pd-item-meta { color: #6b7280; font-size: 11px; white-space: nowrap; }
  #${ROOT_ID} .pd-item-body { color: #374151; margin-top: 3px; white-space: pre-wrap; overflow-wrap: anywhere; }
  #${ROOT_ID} .pd-empty { color: #9ca3af; }
  #${ROOT_ID} .pd-footer {
    border-top: 2.5px solid #2563eb; margin-top: 22px; padding-top: 10px;
    color: #6b7280; font-size: 11px; text-align: center; break-inside: avoid-page;
  }
  #${ROOT_ID} .pd-footer-brand { display: flex; align-items: center; justify-content: center; gap: 8px;
    color: #0f2444; font-weight: 800; font-size: 13px; margin-bottom: 4px; }
  #${ROOT_ID} .pd-footer-logo { width: 24px; height: 24px; border-radius: 6px; }
  /* Emergency wallet card: one card on one page, dashed cut guide. */
  #${ROOT_ID} .ec-wrap { display: flex; flex-direction: column; align-items: center; }
  #${ROOT_ID} .ec-card {
    width: 175mm; max-width: 100%; border: 1.5px dashed #9ca3af; border-radius: 6mm;
    overflow: hidden; break-inside: avoid-page; background: #fff;
  }
  #${ROOT_ID} .ec-head {
    background: #dc2626; color: #fff; display: flex; justify-content: space-between;
    align-items: center; padding: 4mm 6mm;
  }
  #${ROOT_ID} .ec-brand { display: flex; align-items: center; gap: 3.5mm; }
  #${ROOT_ID} .ec-logo { width: 13mm; height: 13mm; border-radius: 3mm; background: #fff; }
  #${ROOT_ID} .ec-head-title { font-size: 21px; font-weight: 800; margin: 0; }
  #${ROOT_ID} .ec-head-sub { font-size: 12px; opacity: .92; margin: 1mm 0 0; }
  #${ROOT_ID} .ec-123 {
    background: #fff; color: #dc2626; font-size: 24px; font-weight: 800;
    border-radius: 3mm; padding: 1.5mm 4mm; direction: ltr;
  }
  #${ROOT_ID} .ec-body { display: flex; gap: 6mm; padding: 5mm 6mm 4mm; align-items: flex-start; }
  #${ROOT_ID} .ec-qr { text-align: center; flex-shrink: 0; }
  #${ROOT_ID} .ec-qr img { width: 52mm; height: 52mm; display: block; }
  #${ROOT_ID} .ec-qr p { color: #374151; font-size: 11.5px; font-weight: 600; margin: 2mm 0 0; }
  #${ROOT_ID} .ec-fields { flex: 1; min-width: 0; }
  #${ROOT_ID} .ec-name { font-size: 23px; font-weight: 800; margin: 0 0 2mm; overflow-wrap: anywhere; }
  #${ROOT_ID} .ec-blood {
    display: inline-block; background: #fef2f2; border: 1.5px solid #dc2626; color: #b91c1c;
    font-size: 19px; font-weight: 800; border-radius: 3mm; padding: 1mm 4mm; margin-bottom: 3mm;
  }
  #${ROOT_ID} .ec-row {
    display: flex; justify-content: space-between; gap: 5mm;
    border-bottom: 1px solid #f3f4f6; padding: 1.6mm 0; font-size: 14.5px;
  }
  #${ROOT_ID} .ec-row:last-child { border-bottom: none; }
  #${ROOT_ID} .ec-label { color: #6b7280; flex-shrink: 0; }
  #${ROOT_ID} .ec-value { font-weight: 700; text-align: end; overflow-wrap: anywhere; }
  #${ROOT_ID} .ec-note { color: #6b7280; font-size: 11px; text-align: center; margin-top: 4mm; }
}
`

function sectionHtml(section) {
  const parts = [`<section class="pd-section"><h2 class="pd-section-title">${escapeHtml(section.title)}</h2>`]
  if (section.rows?.length) {
    parts.push('<div class="pd-grid">')
    for (const [label, value] of section.rows) {
      parts.push(
        `<div class="pd-field"><div class="pd-field-label">${escapeHtml(label)}</div>` +
        `<div class="pd-field-value">${escapeHtml(value || '—')}</div></div>`
      )
    }
    parts.push('</div>')
  }
  if (section.table?.rows?.length) {
    parts.push(`<table${section.table.nowrap ? ' class="pd-nowrap"' : ''}><thead><tr>`)
    section.table.headers.forEach((h, hi) => parts.push(
      `<th${section.table.align?.[hi] === 'center' ? ' class="pd-center"' : ''}>${escapeHtml(h)}</th>`))
    parts.push('</tr></thead><tbody>')
    for (const row of section.table.rows) {
      if (row.group) {
        parts.push(`<tr><td class="pd-group-row" colspan="${section.table.headers.length}">${escapeHtml(row.group)}</td></tr>`)
      } else {
        // الخلية نص، أو {text, rowSpan} لتاريخ يظهر مرة واحدة لكل يوم.
        // محاذاة الأعمدة: القيم الرقمية في المنتصف كجدول العلامات،
        // والتاريخ rowspan بخط عريض مرة واحدة لكل يوم — للعلامات
        // وغازات الدم بتناسق كتابة واحد في الطباعة.
        let col = section.table.headers.length - row.length
        parts.push('<tr>' + row.map(cell => {
          const align = section.table.align?.[col] === 'center' ? 'pd-center' : ''
          if (cell && typeof cell === 'object' && cell.rowSpan) {
            col += 1
            const span = Number(cell.rowSpan) > 1
              ? ` rowspan="${Math.floor(Number(cell.rowSpan))}"` : ''
            return `<td class="pd-date"${span}>${escapeHtml(cell.text || '—')}</td>`
          }
          col += 1
          const cls = align ? ` class="${align}"` : ''
          const text = cell && typeof cell === 'object' ? cell.text : cell
          return `<td${cls}>${escapeHtml(text || '—')}</td>`
        }).join('') + '</tr>')
      }
    }
    parts.push('</tbody></table>')
  }
  if (section.items?.length) {
    for (const item of section.items) {
      parts.push('<div class="pd-item"><div class="pd-item-head">')
      parts.push(`<span class="pd-item-title">${escapeHtml(item.title || '—')}</span>`)
      if (item.meta) parts.push(`<span class="pd-item-meta">${escapeHtml(item.meta)}</span>`)
      parts.push('</div>')
      if (item.body) parts.push(`<div class="pd-item-body">${escapeHtml(item.body)}</div>`)
      parts.push('</div>')
    }
  }
  if (!section.rows?.length && !section.table?.rows?.length && !section.items?.length) {
    parts.push(`<p class="pd-empty">${escapeHtml(section.emptyText || '—')}</p>`)
  }
  parts.push('</section>')
  return parts.join('')
}

// Build the printable document HTML. Pure function (no DOM) so it can be
// unit-tested / rendered to PDF in a headless check with dummy data.
// sections: [{ title, emptyText?, rows?: [[label, value]],
//              table?: { headers: [], rows: [[]] },
//              items?: [{ title, meta?, body? }] }]
export function buildMedicalPrintHtml({
  t, lang = 'ar', title, subtitle, issuedLabel, patientRows = [], sections = [], qrBase64, qrLabel, footerNote,
}) {
  const dir = lang === 'en' ? 'ltr' : 'rtl'
  // QR صورة مولّدة على خادم صحتي فقط — رابط الملف لا يُرسل لخدمة خارجية.
  const qr = qrBase64
    ? `<div class="pd-qr"><img src="data:image/png;base64,${escapeHtml(qrBase64)}" alt="QR" /><p>${escapeHtml(qrLabel || t('امسح للقراءة'))}</p></div>`
    : ''
  return `
<div dir="${dir}" lang="${lang === 'en' ? 'en' : 'ar'}">
  <header class="pd-header">
    <div>
      <div class="pd-brand">
        <img class="pd-logo" src="/icons/icon.svg?v=2" alt="" />
        <div>
          <div class="pd-brand-name">${escapeHtml(t('صحتي'))}</div>
          <div class="pd-brand-tag">sahty-platform.vercel.app</div>
          <h1 class="pd-title">${escapeHtml(title)}</h1>
          <p class="pd-subtitle">${escapeHtml(subtitle || t('منصة صحتي'))}</p>
        </div>
      </div>
      ${issuedLabel ? `<p class="pd-issued">${escapeHtml(issuedLabel)}</p>` : ''}
    </div>
    ${qr}
  </header>
  ${patientRows.length ? sectionHtml({ title: t('بيانات المريض'), rows: patientRows }) : ''}
  ${sections.map(sectionHtml).join('')}
  <footer class="pd-footer">
    <div class="pd-footer-brand"><img class="pd-footer-logo" src="/icons/icon.svg?v=2" alt="" /> ${escapeHtml(t('صحتي'))} — sahty-platform.vercel.app</div>
    <p>${escapeHtml(footerNote || t('هذا التقرير سري وخاص بالمريض — لا يُستخدم إلا للأغراض الطبية'))}</p>
    <p>${escapeHtml(t('تاريخ الطباعة: {date}', { date: new Date().toLocaleString(lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn') }))}</p>
  </footer>
</div>`
}

// Emergency wallet card HTML. Pure function like buildMedicalPrintHtml.
// card comes from GET /api/emergency/qr for the signed-in user only;
// qrBase64 is the server-generated PNG (error correction H) encoding the
// same emergency text, printed large (52mm) so any phone can scan it.
export function buildEmergencyCardPrintHtml({ t, lang = 'ar', card = {}, qrBase64 }) {
  const dir = lang === 'en' ? 'ltr' : 'rtl'
  const list = v => (Array.isArray(v) && v.length ? v.join('، ') : t('لا يوجد'))
  const rows = [
    [t('تاريخ الميلاد'), card.dob],
    [t('الهاتف'), card.phone],
    [t('الحساسية'), list(card.allergies)],
    [t('الأمراض المزمنة'), list(card.chronic_diseases)],
    [t('الأدوية الحالية'), list(card.medications)],
    [t('اتصال الطوارئ'), `${card.ec_name || '—'} — ${card.ec_phone || '—'}`],
  ]
  return `
<div dir="${dir}" lang="${lang === 'en' ? 'en' : 'ar'}" class="ec-wrap">
  <div class="ec-card">
    <div class="ec-head">
      <div class="ec-brand">
        <img class="ec-logo" src="/icons/icon.svg" alt="" />
        <div>
          <h1 class="ec-head-title">${escapeHtml(t('صحتي'))} — 🆘 ${escapeHtml(t('بطاقة طوارئ طبية'))}</h1>
          <p class="ec-head-sub">${escapeHtml(t('امسح QR لفتح ملخص الملف الطبي للقراءة فقط'))}</p>
        </div>
      </div>
      <div class="ec-123">123</div>
    </div>
    <div class="ec-body">
      <div class="ec-qr">
        ${qrBase64 ? `<img src="data:image/png;base64,${escapeHtml(qrBase64)}" alt="QR" />` : ''}
        <p>${escapeHtml(t('امسح بأي هاتف في حالة الطوارئ'))}</p>
      </div>
      <div class="ec-fields">
        <p class="ec-name">${escapeHtml(card.name || '—')}</p>
        <span class="ec-blood">${escapeHtml(t('فصيلة الدم'))}: ${escapeHtml(card.blood_type || '—')}</span>
        ${rows.map(([label, value]) => `<div class="ec-row"><span class="ec-label">${escapeHtml(label)}</span><span class="ec-value">${escapeHtml(value || '—')}</span></div>`).join('')}
      </div>
    </div>
  </div>
  <p class="ec-note">${escapeHtml(t('قصّ البطاقة على الخط المتقطع واحتفظ بها في محفظتك'))} — ${escapeHtml(t('تاريخ الطباعة: {date}', { date: new Date().toLocaleDateString(lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn') }))}</p>
</div>`
}

export function printEmergencyCard(options) {
  mountAndPrint(buildEmergencyCardPrintHtml(options))
}

// Mount the document in #print-root, hide the app while printing, print,
// then clean up. Data must come from the signed-in user's own fetched
// record — this helper never fetches anything itself.
export function printMedicalDocument(options) {
  mountAndPrint(buildMedicalPrintHtml(options))
}

function mountAndPrint(html) {
  if (typeof document === 'undefined') return
  document.getElementById(ROOT_ID)?.remove()
  if (!document.getElementById(STYLE_ID)) {
    const style = document.createElement('style')
    style.id = STYLE_ID
    style.textContent = PRINT_CSS
    document.head.appendChild(style)
  }
  // تذييل رقم الصفحة بلغة المستند نفسه (تقرير English لا تذييل عربي).
  document.getElementById('sahty-print-page-style')?.remove()
  if (/lang="en"/.test(html)) {
    const pageStyle = document.createElement('style')
    pageStyle.id = 'sahty-print-page-style'
    pageStyle.textContent = `@media print { @page { @bottom-center {
      content: "Sahty — sahty-platform.vercel.app · Page " counter(page)
        " of " counter(pages); } } }`
    document.head.appendChild(pageStyle)
  }
  const root = document.createElement('div')
  root.id = ROOT_ID
  root.innerHTML = html
  document.body.appendChild(root)
  document.body.classList.add(BODY_CLASS)

  let cleaned = false
  const cleanup = () => {
    if (cleaned) return
    cleaned = true
    document.body.classList.remove(BODY_CLASS)
    document.getElementById('sahty-print-page-style')?.remove()
    root.remove()
    window.removeEventListener('afterprint', cleanup)
  }
  window.addEventListener('afterprint', cleanup)
  // Fallback for browsers that never fire afterprint (some mobile webviews):
  // keep the document mounted long enough for the preview to render.
  setTimeout(cleanup, 60000)
  window.print()
}
