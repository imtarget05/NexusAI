const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i
function reply(body, status = 200) {
  return Response.json(body,{status,headers:{'Cache-Control':'no-store',
    'X-Content-Type-Options':'nosniff'}})
}
async function authorized(request,db){
  const header=request.headers.get('authorization')||''
  const token=header.startsWith('Bearer ')?header.slice(7):''
  if(!UUID.test(token))return null
  const row=await db.prepare(`SELECT token FROM demo_sessions
    WHERE token=? AND expires_at>datetime('now')`).bind(token).first()
  return row?token:null
}
export async function onRequestGet({request,env}){
  if(!env.DEMO_DB)return reply({error:'database_unavailable'},503)
  try{
    const token=await authorized(request,env.DEMO_DB)
    if(!token)return reply({error:'authentication_required'},401)
    const rows=await env.DEMO_DB.prepare(`SELECT question,answer,citations_json,model,created_at
      FROM demo_history WHERE token=? ORDER BY seq DESC LIMIT 12`).bind(token).all()
    return reply({history:rows.results.map(row=>({question:row.question,answer:row.answer,
      citations:JSON.parse(row.citations_json),model:row.model,created_at:row.created_at}))})
  }catch(_){return reply({error:'database_unavailable'},503)}
}
export async function onRequestDelete({request,env}){
  const origin=request.headers.get('origin')
  if(origin&&origin!==new URL(request.url).origin)return reply({error:'origin_denied'},403)
  if(!env.DEMO_DB)return reply({error:'database_unavailable'},503)
  try{
    const token=await authorized(request,env.DEMO_DB)
    if(!token)return reply({error:'authentication_required'},401)
    const result=await env.DEMO_DB.prepare('DELETE FROM demo_history WHERE token=?').bind(token).run()
    return reply({deleted:result.meta.changes})
  }catch(_){return reply({error:'database_unavailable'},503)}
}
