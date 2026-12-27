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
const key = 'nexus-edge-v1'
let state = JSON.parse(sessionStorage.getItem(key) || 'null') ||
  {role:'ticket',query:initial,sessions:{}}
let documents=[], history=[], citation=null
const save = () => sessionStorage.setItem(key,JSON.stringify(state))
const token = () => state.sessions[state.role]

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
<h2 id="question"></h2><output id="result"></output><small id="model"></small>
<button id="source" hidden></button>
</article>
<h3>Tra cứu nhanh</h3><div id="samples"></div>
</section>
<aside id="library">
<div class="tag">${icon('book')} Thư viện tài liệu</div>
<label><select id="doc" aria-label="Tài liệu"></select>${icon('down')}</label>
<div id="pages"></div>
</aside>
</div>
<footer id="mode">Dữ liệu mẫu · Đang kết nối API<button id="reset">Đặt lại phiên</button></footer>
</main>
<dialog id="dialog"><div class="bar"><b>Lịch sử tra cứu</b><button id="close" aria-label="Đóng">${icon('close')}</button></div><div id="history"></div></dialog>`

async function api(path, options={}){
  const response=await fetch(path,{cache:'no-store',...options})
  const body=await response.json().catch(()=>({}))
  if(!response.ok)throw Error(body.error||'API '+response.status)
  return body
}
async function ensureScope(){
  let current=token()
  if(current){
    try{
      const result=await api('/api/documents',{headers:{Authorization:'Bearer '+current}})
      documents=result.documents;return
    }catch(error){if(error.message!=='authentication_required')throw error}
  }
  const created=await api('/api/session',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({scope:state.role})})
  state.sessions[state.role]=created.token;save();current=created.token
  const result=await api('/api/documents',{headers:{Authorization:'Bearer '+current}})
  documents=result.documents
}
async function loadHistory(){
  const result=await api('/api/history',{headers:{Authorization:'Bearer '+token()}})
  history=result.history
}
function openDoc(){
  const doc=documents.find(item=>item.key===$('doc').value)
  if(!doc)return
  $('pages').replaceChildren(...doc.lines.map((line,index)=>{
    const p=document.createElement('p')
    p.textContent=line
    if(citation?.doc_id===doc.key&&citation.line_index===index)p.className='selected'
    return p
  }))
}
function showDocuments(){
  $('doc').replaceChildren(...documents.map(doc=>new Option(doc.title,doc.key)))
  if(citation&&documents.some(doc=>doc.key===citation.doc_id))$('doc').value=citation.doc_id
  openDoc()
}
function showAnswer(question,answer,citations=[],model='none'){
  citation=citations[0]||null
  $('question').textContent=question
  $('result').textContent=answer
  $('model').textContent=model.startsWith('@cf/')?'Workers AI · câu trả lời trích nguyên văn nguồn':
    model==='none'?'Không gọi model khi thiếu bằng chứng':'Tra cứu nguyên văn nguồn'
  $('source').hidden=!citation
  $('source').textContent=citation?`${citation.title} · Mục ${citation.line_index+1} →`:''
  showDocuments()
}
function choice(query){
  const button=document.createElement('button')
  button.textContent=query
  button.onclick=()=>{$('dialog').close();submit(query)}
  return button
}
function showSamples(){
  const examples=state.role==='ticket'?
    ['Phí đổi ngày?',initial,'Hủy vé trước 12 giờ có được hoàn tiền?','Nhà xe hủy chuyến thì sao?']:
    ['Xách tay bao nhiêu kg?','Hành lý ký gửi?','Hành lý vượt định mức?']
  $('samples').replaceChildren(...[...examples,'Xe khởi hành lúc nào?','Khung giờ hỗ trợ?']
    .filter(question=>question!==state.query).slice(0,4).map(choice))
}
async function submit(query){
  if(!query.trim())return
  state.query=query.trim();save();$('q').value=state.query
  $('question').textContent=state.query
  $('result').textContent='Đang tra cứu tài liệu…'
  $('source').hidden=true
  $('ask').disabled=true
  try{
    const result=await api('/api/chat',{method:'POST',headers:{'Content-Type':'application/json',
      Authorization:'Bearer '+token()},body:JSON.stringify({question:state.query})})
    showAnswer(state.query,result.answer,result.citations,result.model)
    await loadHistory()
  }catch(error){
    $('result').textContent='Không thể tra cứu: '+error.message
    $('model').textContent=''
  }finally{$('ask').disabled=false;showSamples()}
}
async function boot(){
  $('role').value=state.role;$('q').value=state.query||initial
  try{
    await ensureScope();await loadHistory()
    $('mode').firstChild.textContent='API + D1 · tài liệu mẫu · AI chọn trích đoạn'
    if(history.length){
      const latest=history[0];state.query=latest.question
      $('q').value=state.query
      showAnswer(latest.question,latest.answer,latest.citations,latest.model)
    }else{
      citation=null;showDocuments()
      $('question').textContent='Đặt câu hỏi theo tài liệu'
      $('result').textContent='Chọn một câu hỏi mẫu hoặc nhập câu hỏi để tra cứu.'
      $('source').hidden=true;$('model').textContent=''
    }
    showSamples();save()
  }catch(error){
    $('result').textContent='API chưa sẵn sàng: '+error.message
    $('question').textContent='Không thể tải tài liệu'
    $('mode').firstChild.textContent='API chưa sẵn sàng · dữ liệu mẫu'
  }
}
$('search').onsubmit=event=>{event.preventDefault();submit($('q').value)}
$('q').onfocus=event=>event.target.select()
$('role').onchange=async event=>{
  state.role=event.target.value;save()
  await boot()
  if(state.query)await submit(state.query)
}
$('doc').onchange=openDoc
$('source').onclick=()=>{
  if(!citation)return
  $('doc').value=citation.doc_id;openDoc()
  $('library').scrollIntoView({block:'nearest'})
  $('doc').focus({preventScroll:true})
}
$('recent').onclick=()=>{
  $('history').replaceChildren(...history.map(item=>{
    const button=document.createElement('button')
    button.textContent=item.question
    button.onclick=()=>{$('dialog').close();state.query=item.question;save();$('q').value=item.question;
      showAnswer(item.question,item.answer,item.citations,item.model);showSamples()}
    return button
  }))
  if(!history.length)$('history').textContent='Chưa có lượt tra cứu.'
  $('dialog').showModal()
}
$('close').onclick=()=>$('dialog').close()
$('reset').onclick=async()=>{
  try{
    for(const current of Object.values(state.sessions))await api('/api/history',{
      method:'DELETE',headers:{Authorization:'Bearer '+current}})
  }catch(_){ /* Expired demo sessions are inaccessible and discarded locally. */ }
  state={role:'ticket',query:initial,sessions:{}}
  history=[];save();await boot()
}
boot()
