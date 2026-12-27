const SCOPES = new Set(['ticket', 'bag'])
function reply(body, status = 200) {
  return Response.json(body, {status, headers: {'Cache-Control': 'no-store',
    'X-Content-Type-Options': 'nosniff'}})
}
export async function onRequestPost({request, env}) {
  if (request.headers.get('content-type')?.split(';')[0] !== 'application/json') return reply({error:'json_required'},415)
  const origin = request.headers.get('origin')
  if (origin && origin !== new URL(request.url).origin) return reply({error:'origin_denied'},403)
  const raw = await request.text()
  if (raw.length > 512) return reply({error:'payload_too_large'},413)
  let body
  try { body = JSON.parse(raw) } catch (_) { return reply({error:'invalid_json'},400) }
  if (!SCOPES.has(body?.scope)) return reply({error:'invalid_scope'},400)
  if (!env.DEMO_DB) return reply({error:'database_unavailable'},503)
  const token = crypto.randomUUID()
  try {
    await env.DEMO_DB.prepare(`DELETE FROM demo_sessions WHERE expires_at<datetime('now','-7 days')`).run()
    await env.DEMO_DB.prepare(`INSERT INTO demo_sessions(token,scope,expires_at)
      VALUES(?,?,datetime('now','+1 day'))`).bind(token,body.scope).run()
    return reply({token,scope:body.scope,expires_in_seconds:86400},201)
  } catch (_) { return reply({error:'database_unavailable'},503) }
}
