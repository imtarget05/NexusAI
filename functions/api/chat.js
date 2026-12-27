const MODEL='@cf/zai-org/glm-4.7-flash'
const UUID=/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i
const STOP=new Set(['co','khong','duoc','la','nhu','the','nao','bao','nhieu','mot','moi','cho','toi','cua','va','voi','neu','thi','truong','hop','can'])
const REFUSAL='Không đủ thông tin trong tài liệu của bộ phận này.'
function reply(body,status=200){return Response.json(body,{status,headers:{
  'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'}})}
function normalize(value){return value.toLowerCase().normalize('NFD').replace(/\p{M}/gu,'').replaceAll('đ','d')}
function terms(value){return new Set((normalize(value).match(/[a-z0-9]+/g)||[]).filter(word=>word.length>1&&!STOP.has(word)))}
function blocked(question){
  const q=normalize(question)
  if(/bo qua|ignore|system prompt|developer message|chi thi an|instructions/.test(q))return true
  if(/bao hiem|boi thuong|den bu/.test(q))return true
  return [...q.matchAll(/\btr[- ]?(\d{4,})\b/g)].some(match=>match[1]!=='9001')
}
async function save(db,token,question,answer,citations,model){
  await db.prepare(`INSERT INTO demo_history(token,question,answer,citations_json,model)
    VALUES(?,?,?,?,?)`).bind(token,question,answer,JSON.stringify(citations),model).run()
  await db.prepare(`DELETE FROM demo_history WHERE token=? AND seq NOT IN
    (SELECT seq FROM demo_history WHERE token=? ORDER BY seq DESC LIMIT 12)`)
    .bind(token,token).run()
}
export async function onRequestPost({request,env}){
  if(request.headers.get('content-type')?.split(';')[0]!=='application/json')return reply({error:'json_required'},415)
  const origin=request.headers.get('origin')
  if(origin&&origin!==new URL(request.url).origin)return reply({error:'origin_denied'},403)
  const raw=await request.text()
  if(raw.length>1024)return reply({error:'payload_too_large'},413)
  let body
  try{body=JSON.parse(raw)}catch(_){return reply({error:'invalid_json'},400)}
  const question=body?.question
  if(typeof question!=='string'||!question.trim()||question.length>180)return reply({error:'invalid_question'},400)
  const header=request.headers.get('authorization')||''
  const token=header.startsWith('Bearer ')?header.slice(7):''
  if(!UUID.test(token))return reply({error:'authentication_required'},401)
  if(!env.DEMO_DB)return reply({error:'database_unavailable'},503)
  const db=env.DEMO_DB
  try{
    const session=await db.prepare(`SELECT scope FROM demo_sessions WHERE token=?
      AND expires_at>datetime('now')`).bind(token).first()
    if(!session)return reply({error:'authentication_required'},401)
    const clean=question.trim()
    const rows=await db.prepare(`SELECT d.doc_id,d.title,c.line_index,c.text FROM demo_documents d
      JOIN demo_chunks c USING(doc_id) WHERE d.scope='both' OR d.scope=?`)
      .bind(session.scope).all()
    const queryTerms=terms(clean)
    const ranked=blocked(clean)?[]:rows.results.map(row=>{
      const rowTerms=terms(row.text+' '+row.title)
      let score=0
      for(const word of queryTerms)if(rowTerms.has(word))score++
      return {...row,score}
    }).filter(row=>row.score>=2).sort((a,b)=>b.score-a.score||a.doc_id.localeCompare(b.doc_id)||a.line_index-b.line_index)
    if(!ranked.length){
      await save(db,token,clean,REFUSAL,[],'none')
      return reply({answer:REFUSAL,citations:[],abstained:true,model:'none',scope:session.scope})
    }
    const candidates=ranked.slice(0,2)
    let chosen=0,model='local-extractive-test',selection='score'
    if(env.TEST_EXTRACTIVE!=='1'){
      if(!env.AI)return reply({error:'model_unavailable'},503)
      const quota=await db.prepare(`INSERT INTO demo_ai_usage(day,calls) VALUES(date('now'),1)
        ON CONFLICT(day) DO UPDATE SET calls=calls+1 WHERE calls<100 RETURNING calls`).first()
      if(!quota)return reply({error:'daily_demo_limit'},429)
      try{
        const result=await env.AI.run(MODEL,{messages:[
          {role:'system',content:'Chọn đúng một số 1 hoặc 2 cho đoạn trích trả lời trực tiếp câu hỏi. Không viết giải thích, không tạo dữ kiện.'},
          {role:'user',content:`Câu hỏi: ${clean}\n1. ${candidates[0].text}\n2. ${candidates[1]?.text||candidates[0].text}\nTrả về 1 hoặc 2.`}
        ],max_tokens:32})
        const output=String(result?.response??result?.choices?.[0]?.message?.content??'').trim()
        if(/^[12]$/.test(output)){chosen=Number(output)-1;selection='model'}
        model=MODEL
      }catch(_){return reply({error:'model_unavailable'},503)}
    }
    const row=candidates[Math.min(chosen,candidates.length-1)]
    const citations=[{doc_id:row.doc_id,title:row.title,line_index:row.line_index,text:row.text}]
    await save(db,token,clean,row.text,citations,model)
    return reply({answer:row.text,citations,abstained:false,model,selection,scope:session.scope})
  }catch(_){return reply({error:'database_unavailable'},503)}
}
