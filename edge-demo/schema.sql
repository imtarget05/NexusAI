CREATE TABLE IF NOT EXISTS demo_documents (
  doc_id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  scope TEXT NOT NULL CHECK (scope IN ('ticket','bag','both'))
);
CREATE TABLE IF NOT EXISTS demo_chunks (
  doc_id TEXT NOT NULL REFERENCES demo_documents(doc_id),
  line_index INTEGER NOT NULL,
  text TEXT NOT NULL,
  PRIMARY KEY(doc_id,line_index)
);
CREATE TABLE IF NOT EXISTS demo_sessions (
  token TEXT PRIMARY KEY,
  scope TEXT NOT NULL CHECK (scope IN ('ticket','bag')),
  expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS demo_history (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  token TEXT NOT NULL REFERENCES demo_sessions(token) ON DELETE CASCADE,
  question TEXT NOT NULL,
  answer TEXT NOT NULL,
  citations_json TEXT NOT NULL,
  model TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS demo_history_token_seq ON demo_history(token,seq DESC);
CREATE TABLE IF NOT EXISTS demo_ai_usage (
  day TEXT PRIMARY KEY,
  calls INTEGER NOT NULL CHECK (calls BETWEEN 0 AND 100)
);
