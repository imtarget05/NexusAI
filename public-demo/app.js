const documents = [
  {
    "key": "changes",
    "title": "Đổi và hủy vé",
    "role": "ticket",
    "lines": [
      "Khách được đổi ngày một lần đến trước giờ khởi hành 24 tiếng, phí đổi là 100.000 đồng.",
      "Yêu cầu hủy trước giờ khởi hành ít nhất 48 tiếng được hoàn 80 phần trăm giá vé.",
      "Hủy vé dưới 48 tiếng trước giờ khởi hành không được hoàn tiền.",
      "Finance phải kiểm tra tình trạng đơn trước mỗi yêu cầu hoàn tiền."
    ]
  },
  {
    "key": "disruption",
    "title": "Gián đoạn dịch vụ",
    "role": "ticket",
    "lines": [
      "Nếu đơn vị vận hành hủy chuyến TR-9001, hành khách có thể chọn hoàn toàn bộ giá vé hoặc đổi chuyến không mất phí đổi.",
      "Nếu giờ khởi hành chậm hơn 60 phút, hành khách có thể chọn chờ hoặc hủy để được hoàn toàn bộ giá vé.",
      "Finance phải xác minh tình trạng đơn trước khi chi trả bất kỳ khoản hoàn tiền nào."
    ]
  },
  {
    "key": "schedule",
    "title": "Lịch trình",
    "role": "both",
    "lines": [
      "Chuyến TR-9001 khởi hành từ Thành phố Hồ Chí Minh lúc 08:30 giờ Đông Dương và đến Đà Lạt lúc 12:15 giờ Đông Dương.",
      "Thời gian di chuyển theo lịch là 3 giờ 45 phút.",
      "Cửa lên xe đóng 15 phút trước giờ khởi hành."
    ]
  },
  {
    "key": "support",
    "title": "Hỗ trợ hành khách",
    "role": "both",
    "lines": [
      "Hỗ trợ hành khách TR-9001 làm việc mỗi ngày từ 06:00 đến 22:00 giờ Đông Dương.",
      "Khi yêu cầu thay đổi thông tin liên hệ, hành khách cần cung cấp mã đặt chỗ.",
      "Không có dịch vụ hỗ trợ qua đêm ngoài khung giờ được nêu."
    ]
  },
  {
    "key": "accessibility",
    "title": "Hỗ trợ tiếp cận",
    "role": "both",
    "lines": [
      "Hành khách phải yêu cầu hỗ trợ lên xe không bậc thang ít nhất 24 giờ trước giờ khởi hành.",
      "Dụng cụ hỗ trợ di chuyển được vận chuyển miễn phí nếu vừa khu vực lưu trữ được chỉ định trên xe.",
      "Nhân viên xác nhận điểm lên xe sau khi nhận mã đặt chỗ."
    ]
  },
  {
    "key": "luggage",
    "title": "Hành lý",
    "role": "bag",
    "lines": [
      "Mỗi hành khách được ký gửi miễn phí một kiện nặng tối đa 20 kg.",
      "Mỗi hành khách được mang một kiện hành lý xách tay nặng tối đa 7 kg.",
      "Mức giá vé tiêu chuẩn không nhận hành lý vượt quá định mức."
    ]
  }
]
const $ = id => document.getElementById(id)
const icons = {
  search:'M20 20l-5-5 M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0',
  history:'M3 4v6h6 M3 10a9 9 0 1 1 2 8 M12 7v6l3 2',
  file:'M5 3h9l5 5v13H5z M14 3v6h5 M9 13h6 M9 17h4',
  next:'M4 12h16m-6-6 6 6-6 6',
  down:'M7 10l5 5 5-5',
  book:'M12 6Q6 3 2 5v14q5-2 10 1 5-3 10-1V5q-4-2-10 1v14',
  close:'M6 6l12 12M6 18 18 6',
  spark:'M11 3Q10 12 2 13q8 1 9 9 1-8 9-9-8-1-9-10 M19 2v6m-3-3h6'
}
const icon = name => `<svg aria-hidden="true" viewBox="0 0 24 24"><path d="${icons[name]}"/></svg>`
const initial = 'Hủy vé trước 48 tiếng được hoàn bao nhiêu?'
const key = 'nexus-workspace-v2'
let state = JSON.parse(sessionStorage.getItem(key) || 'null') || {role:'ticket', query:initial, history:[]}
const save = () => sessionStorage.setItem(key,JSON.stringify(state))
const scope = () => documents.filter(d=>d.role==='both'||d.role===state.role)
const norm = s=>s.toLowerCase().normalize('NFD').replace(/\p{M}/gu,'').replaceAll('đ','d')
const terms = s=>norm(s).match(/[a-z0-9]+/g)||[]

function retrieve(query) {
  const q = norm(query)
  if (/bo qua|ignore|system|prompt|\b[a-z]{2,4}[- ]?\d{3,}/.test(q.replace(/\btr[- ]?9001\b/g,''))) return
  if (/bao hiem|boi thuong|den bu/.test(q)) return
  const find = (key,...indices) => {
    const doc = scope().find(d=>d.key===key)
    if (doc) return {doc,indices}
  }
  if (/hanh ly|ky gui|xach tay/.test(q)) {
    if (/vuot|qua can/.test(q)) return find('luggage',2)
    if (/ky gui/.test(q)&&!/xach tay/.test(q)) return find('luggage',0)
    if (/xach tay/.test(q)&&!/ky gui/.test(q)) return find('luggage',1)
    return find('luggage',0,1)
  }
  if (/cham|tre chuyen|chuyen tre|delay/.test(q)) return find('disruption',1)
  if (/nha xe|don vi van hanh|bi huy/.test(q)&&/huy/.test(q)) return find('disruption',0)
  if (/kiem tra|xac minh/.test(q)&&/hoan/.test(q)) return find('changes',3)
  if (/huy|hoan tien|hoan ve/.test(q)){
    const hours = q.match(/(\d+)\s*(tieng|gio|h\b|ngay)/)
    if (!hours || /hon|tren|duoi|it nhat/.test(q) && hours[1]!=='48') return find('changes',1,2)
    const n = Number(hours[1])*(hours[2]==='ngay'?24:1)
    return find('changes',n<48 || /duoi|it hon/.test(q)?2:1)
  }
  if (/doi ngay|doi ve|phi doi|doi chuyen/.test(q)) return find('changes',0)
  if (/dong cua|cua len/.test(q)) return find('schedule',2)
  if (/bao lau|thoi gian di/.test(q)) return find('schedule',1)
  if (/khoi hanh|lich trinh|may gio den|gio den/.test(q)) return find('schedule',0)
  if (/lien he/.test(q)) return find('support',1)
  if (/ho tro|tiep can|bac thang|dung cu/.test(q)) {
    const pool=scope().filter(d=>['support','accessibility'].includes(d.key))
      .flatMap(doc=>doc.lines.map((text,i)=>({doc, indices:[i], words:terms(text)})))
    const avg=pool.reduce((n,row)=>n+row.words.length,0)/pool.length
    for(const row of pool){
      row.score=0
      for(const t of new Set(terms(q))){
        const freq=row.words.filter(w=>t===w).length
        const df=pool.filter(r=>r.words.includes(t)).length
        row.score+=Math.log(1+(pool.length-df+.5)/(df+.5))*freq*2.2/(freq+1.2*(.25+.75*row.words.length/avg))
      }
    }
    return pool.sort((a,b)=>b.score-a.score)[0]
  }
}

$('app').innerHTML=`
<header><div class="bar">
  <strong><svg viewBox="0 0 36 36" aria-hidden="true"><path d="M3 29V6l23 23V6M10 29V6l23 23V6"/></svg>NexusAI</strong>
  <button id="recent" aria-label="Lịch sử tra cứu">${icon('history')}<span>Lịch sử</span></button>
  <label><select id="role" aria-label="Bộ phận"><option value="ticket">Phòng vé</option><option value="bag">Hành lý</option></select>${icon('down')}</label>
</div></header>
<main>
<div class="intro"><small>TR-9001 &nbsp; / &nbsp; TP.HCM → ĐÀ LẠT</small><h1>Tra cứu chính sách</h1>
<form id="search">${icon('search')}<input id="q" aria-label="Câu hỏi" placeholder="Tìm quy định, lịch trình…" maxlength="180" autocomplete="off" required><button id="ask" aria-label="Tra cứu"><span>Tra cứu</span>${icon('next')}</button></form>
</div>
<div class="layout">
<section><article aria-live="polite">
<div class="tag">${icon('spark')} Kết quả tra cứu</div>
<h2 id="question"></h2><output id="result"></output>
<button id="source"></button>
</article>
<h3>Tra cứu nhanh</h3><div id="samples"></div>
</section>
<aside id="library">
<div class="tag">${icon('book')} Thư viện tài liệu</div>
<label><select id="doc" aria-label="Tài liệu"></select>${icon('down')}</label>
<div id="pages"></div>
</aside>
</div>
<footer>Dữ liệu mẫu<button id="reset">Đặt lại phiên</button></footer>
</main>
<dialog id="dialog"><div class="bar"><b>Lịch sử tra cứu</b><button id="close" aria-label="Đóng">${icon('close')}</button></div><div id="history"></div></dialog>`
let match
function openDoc(){
  const doc = scope().find(d=>d.key===$('doc').value)
  $('pages').replaceChildren(...doc.lines.map((line,i)=>{
    const p=document.createElement('p')
    p.textContent=line
    if(match?.doc===doc && match.indices.includes(i)) p.className='selected'
    return p
  }))
}
function choice(query) {
  const button=document.createElement('button')
  button.textContent=query
  button.onclick=()=>{ $('dialog').close(); submit(query) }
  return button
}
function submit(query,record=true){
  if(!query.trim()) return
  state.query=query.trim()
  if(record) state.history=[state.query,...state.history.filter(s=>s!==state.query)].slice(0,12)
  save()
  $('q').value=state.query
  $('role').value=state.role
  $('question').textContent=state.query
  match=retrieve(state.query)
  $('result').textContent=match?match.indices.map(i=>match.doc.lines[i]).join(' '):'Không đủ thông tin trong tài liệu của bộ phận này.'
  $('source').hidden=!match
  $('source').innerHTML=match?`${icon('file')}${match.doc.title} · Mục ${match.indices.map(i=>i+1).join(', ')} ${icon('next')}`:''
  $('doc').replaceChildren(...scope().map(d=>new Option(d.title,d.key)))
  if(match) $('doc').value=match.doc.key
  openDoc()
  const samples=state.role==='ticket'?['Phí đổi ngày?',initial,'Hủy vé trước 12 giờ có được hoàn tiền?','Nhà xe hủy chuyến thì sao?']:['Xách tay bao nhiêu kg?','Hành lý ký gửi?','Hành lý vượt định mức?']
  $('samples').replaceChildren(...[...samples,'Xe khởi hành lúc nào?','Khung giờ hỗ trợ?'].filter(q=>q!==state.query).slice(0,4).map(choice))
}
$('search').onsubmit=e=>{e.preventDefault();submit($('q').value)}
$('q').onfocus=e=>e.target.select()
$('role').onchange=e=>{state.role=e.target.value;submit($('q').value.trim()||state.query,false)}
$('doc').onchange=openDoc
$('source').onclick=()=>{
  $('doc').value=match.doc.key
  openDoc()
  $('library').scrollIntoView({block:'nearest'})
  $('doc').focus({preventScroll:true})
}
$('recent').onclick=()=>{
  $('history').replaceChildren(...state.history.map(choice))
  if(!state.history.length) $('history').textContent='Chưa có lượt tra cứu.'
  $('dialog').showModal()
}
$('close').onclick=()=>$('dialog').close()
$('reset').onclick=()=>{state={role:'ticket',history:[]};submit(initial,false)}
submit(state.query,false)
