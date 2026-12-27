const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i
function reply(body, status = 200) {
  return Response.json(body,{status,headers:{'Cache-Control':'no-store',
    'X-Content-Type-Options':'nosniff'}})
}
export async function onRequestGet({request, env}) {
  const header=request.headers.get('authorization')||''
  const token=header.startsWith('Bearer ')?header.slice(7):''
  if(!UUID.test(token))return reply({error:'authentication_required'},401)
  if(!env.DEMO_DB)return reply({error:'database_unavailable'},503)
  try {
    const session=await env.DEMO_DB.prepare(`SELECT scope FROM demo_sessions
      WHERE token=? AND expires_at>datetime('now')`).bind(token).first()
    if(!session)return reply({error:'authentication_required'},401)
    const rows=await env.DEMO_DB.prepare(`SELECT d.doc_id,d.title,c.line_index,c.text
      FROM demo_documents d JOIN demo_chunks c USING(doc_id)
      WHERE d.scope='both' OR d.scope=? ORDER BY d.doc_id,c.line_index`)
      .bind(session.scope).all()
    const documents=[]
    for(const row of rows.results){
      let doc=documents.find(item=>item.key===row.doc_id)
      if(!doc){doc={key:row.doc_id,title:row.title,lines:[]};documents.push(doc)}
      doc.lines[row.line_index]=row.text
    }
    return reply({scope:session.scope,documents})
  }catch(_){return reply({error:'database_unavailable'},503)}
}
