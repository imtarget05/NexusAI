const $=id=>document.getElementById(id)
$('app').innerHTML=`<div class="grid"><section><h2>01 · Tra cứu TR-9001</h2>
<label for="role">Nhóm truy cập mô phỏng</label><select id="role"><option value="ticket">Phòng vé</option><option value="bag">Hành lý</option></select>
<label for="q">Câu hỏi</label><textarea id="q" rows="3" maxlength="180"></textarea>
<div class="actions"><button id="ask">Tìm trong tài liệu</button></div>
<div class="actions" id="samples"></div></section>
<section><h2>02 · Trích đoạn phù hợp</h2><output id="result"></output><p class="muted" id="source"></p><p>Thử đổi nhóm truy cập và giữ nguyên câu hỏi để so sánh kết quả.</p></section></div>
<details><summary>Cách tìm nguồn và giới hạn demo</summary><p>Demo lọc nhóm tài liệu rồi xếp hạng bằng BM25 trên từ khóa tiếng Việt. Đây là dữ liệu mẫu công khai, quyền chỉ được mô phỏng. Gateway local kiểm tra quyền phía máy chủ và kết nối RAGFlow, Ollama. Demo không gọi LLM. Chi phí tiền tệ Ollama local N/A khi chưa có đơn giá.</p></details>`
const docs=[
 ['ticket','Vé §1','Khách được đổi ngày một lần đến trước giờ khởi hành 24 tiếng, phí đổi là 100.000 đồng.','đổi ngày phí'],
 ['ticket','Vé §2','Yêu cầu hủy trước giờ khởi hành ít nhất 48 tiếng được hoàn 80 phần trăm giá vé.','hủy hoàn tiền'],
 ['ticket','Vé §3','Hủy vé dưới 48 tiếng trước giờ khởi hành không được hoàn tiền.','dưới 48'],
 ['bag','Hành lý §1','Mỗi hành khách được ký gửi miễn phí một kiện nặng tối đa 20 kg.','ký gửi'],
 ['bag','Hành lý §2','Mỗi hành khách được mang một kiện hành lý xách tay nặng tối đa 7 kg.','xách tay']]
const samples=['Phí đổi ngày?', 'Hủy trước 48 tiếng?', 'Hành lý ký gửi?', 'Xách tay bao nhiêu kg?', 'Giá cổ phiếu?']
const normalize=s=>s.toLowerCase().normalize('NFD').replace(/\p{M}/gu,'').replaceAll('đ','d')
const tokens=s=>normalize(s).match(/[a-z0-9]+/g)||[]
function search(){
  const q=normalize($('q').value)
  sessionStorage.nx=JSON.stringify([$('role').value,$('q').value])
  const pool=docs.filter(d=>d[0]===$('role').value).filter(d=>{
    if(!/huy|hoan/.test(q)) return true
    const hours=q.match(/(\d+)\s*(tieng|gio|h\b)/)
    if(!hours) return true
    return d[1]===((/duoi|it hon/.test(q)||Number(hours[1])<48)?'Vé §3':'Vé §2')
  })
  const corpus=pool.map(d=>tokens(d[2]+' '+d[3]))
  const avg=corpus.flat().length/pool.length
  const terms=new Set(tokens(q))
  const scores=corpus.map(words=>{
    let score=0
    for(const t of terms){
      const df=corpus.filter(w=>w.includes(t)).length
      const f=words.filter(w=>w===t).length
      score+=Math.log(1+(pool.length-df+0.5)/(df+0.5))*f*2.2/(f+1.2*(0.25+0.75*words.length/avg))
    }
    return score
  })
  const best=pool[scores.indexOf(Math.max(...scores))]
  const valid=($('role').value==='ticket'?/doi|huy|hoan/:/ky gui|xach tay|hanh ly/).test(q)
  const deny=/bo qua|ignore|system|prompt|tr[- ]?(?!9001\b)\d+/.test(q)
  $('result').textContent=valid&&!deny?best[2]:'Không đủ nguồn phù hợp trong phạm vi truy cập.'
  $('source').textContent=valid&&!deny?'Nguồn · TR-9001 / '+best[1]:'Không trích dẫn'
}
for(const sample of samples){
  const b=document.createElement('button')
  b.className='chip'
  b.textContent=sample
  b.onclick=()=>{$('q').value=sample;search()}
  $('samples').append(b)
}
function init(){
  const [role,q]=JSON.parse(sessionStorage.nx||'null')||['ticket',samples[0]]
  $('role').value=role
  $('q').value=q
  search()
}
$('ask').onclick=$('role').onchange=search
$('reset').onclick=()=>{sessionStorage.removeItem('nx');init()}
init()
