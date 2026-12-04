BEGIN TRANSACTION;
CREATE TABLE action_requests (action_id TEXT PRIMARY KEY, created_at TEXT NOT NULL,
                                         state TEXT NOT NULL, record TEXT NOT NULL, source TEXT, reason TEXT);
INSERT INTO "action_requests" VALUES('OP-UPGRADE00001','2026-12-04T22:40:44.936384+00:00','approval','{"action_id":"OP-UPGRADE00001","connector":"contract","operation":"block_client","state":"approval","target":"198.51.100.7"}',NULL,NULL);
INSERT INTO "action_requests" VALUES('OP-UPGRADE00002','2026-12-04T22:40:44.939444+00:00','rejected','{"action_id":"OP-UPGRADE00002","connector":"contract","operation":"rate_limit_logins","state":"rejected","target":"198.51.100.8"}',NULL,NULL);
CREATE TABLE agent_controls (id INTEGER PRIMARY KEY CHECK (id = 1), controls TEXT NOT NULL,
                                        executions TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE autonomy_ledger (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL,
                                         proposal_id TEXT NOT NULL, action TEXT NOT NULL, outcome TEXT NOT NULL);
CREATE TABLE decision_captures (decision_id TEXT PRIMARY KEY, saved_at TEXT NOT NULL,
                                           digest TEXT NOT NULL, capture BLOB NOT NULL);
CREATE TABLE decision_chain (seq INTEGER PRIMARY KEY AUTOINCREMENT, decision_id TEXT NOT NULL,
                                        kind TEXT NOT NULL, record_digest TEXT NOT NULL, prev TEXT NOT NULL,
                                        digest TEXT NOT NULL);
INSERT INTO "decision_chain" VALUES(1,'DEC-UPGRADE-1','saved','272e592fa713b910ad01ed445d8579274f5538cad2103c341e6924a2c19099b4','0000000000000000000000000000000000000000000000000000000000000000','616afc3a2a17530892526d3580f69c8c7a32445998df01ee703d07f584c26020');
CREATE TABLE decisions (decision_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, action TEXT NOT NULL,
                                   state TEXT NOT NULL, caution_at TEXT, record TEXT NOT NULL);
INSERT INTO "decisions" VALUES('DEC-UPGRADE-1','2026-11-20T10:01:00+00:00','block_client','proposed',NULL,'{"action":"block_client","created_at":"2026-11-20T10:01:00+00:00","decision_id":"DEC-UPGRADE-1","state":"proposed"}');
CREATE TABLE flow_graphs (run_id TEXT PRIMARY KEY, saved_at TEXT NOT NULL, graph TEXT NOT NULL);
CREATE TABLE incident_events (id INTEGER PRIMARY KEY AUTOINCREMENT, incident_id TEXT NOT NULL,
                                         at TEXT NOT NULL, kind TEXT NOT NULL, record TEXT NOT NULL);
INSERT INTO "incident_events" VALUES(1,'INC-UPGRADE-1','2026-11-20T10:00:00+00:00','note','{"at":"2026-11-20T10:00:00+00:00","kind":"note","text":"synthetic"}');
CREATE TABLE incidents (incident_id TEXT PRIMARY KEY, run_id TEXT, opened_at TEXT NOT NULL,
                                   closed_at TEXT, status TEXT NOT NULL, record TEXT NOT NULL);
INSERT INTO "incidents" VALUES('INC-UPGRADE-1','rrrrrrrrrrrrrrrrrrrrrrrr','2026-11-20T10:00:00+00:00','2026-11-20T10:05:00+00:00','closed','{"closed_at":"2026-11-20T10:05:00+00:00","incident_id":"INC-UPGRADE-1","opened_at":"2026-11-20T10:00:00+00:00","run_id":"rrrrrrrrrrrrrrrrrrrrrrrr","status":"closed","title":"Synthetic sign-ins"}');
INSERT INTO "incidents" VALUES('INC-UPGRADE-2','rrrrrrrrrrrrrrrrrrrrrrrr','2026-11-20T11:00:00+00:00',NULL,'open','{"closed_at":null,"incident_id":"INC-UPGRADE-2","opened_at":"2026-11-20T11:00:00+00:00","run_id":"rrrrrrrrrrrrrrrrrrrrrrrr","status":"open","title":"Synthetic burst"}');
CREATE TABLE lease (name TEXT PRIMARY KEY, holder TEXT NOT NULL, acquired_at TEXT NOT NULL,
                               renewed_at TEXT NOT NULL, expires_at TEXT NOT NULL);
CREATE TABLE metric_profiles (connector TEXT PRIMARY KEY, profile TEXT NOT NULL,
                                         updated_at TEXT NOT NULL);
CREATE TABLE model_ledger (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL,
                                      kind TEXT NOT NULL, calls INTEGER NOT NULL);
CREATE TABLE operations (operation_id TEXT PRIMARY KEY, created_at TEXT NOT NULL,
                                    state TEXT NOT NULL, record TEXT NOT NULL);
CREATE TABLE restore_offered (run_id TEXT NOT NULL, key TEXT NOT NULL, offered_at TEXT NOT NULL,
                                         PRIMARY KEY (run_id, key));
INSERT INTO "restore_offered" VALUES('rrrrrrrrrrrrrrrrrrrrrrrr','evt-000041','2026-12-04T22:40:44.949054+00:00');
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL);
INSERT INTO "settings" VALUES('connector','"contract/upgrade_demo"','2026-12-04T22:40:44.923093+00:00');
INSERT INTO "settings" VALUES('autonomy_mode','"approval_only"','2026-12-04T22:40:44.925666+00:00');
INSERT INTO "settings" VALUES('decision_chain_head','{"base":"0000000000000000000000000000000000000000000000000000000000000000","count":1,"head":"616afc3a2a17530892526d3580f69c8c7a32445998df01ee703d07f584c26020","seal":"0dc8161243b58b59dee990e1056cb0d19514a342f5e8342120f82c7c2f573507"}','2026-12-04T22:40:44.943134+00:00');
CREATE TABLE watch_cursor (run_id TEXT PRIMARY KEY, sequence INTEGER NOT NULL,
                                      pending TEXT NOT NULL, resync INTEGER NOT NULL DEFAULT 0,
                                      updated_at TEXT NOT NULL);
INSERT INTO "watch_cursor" VALUES('rrrrrrrrrrrrrrrrrrrrrrrr',42,'[]',0,'2026-12-04T22:40:44.946140+00:00');
CREATE INDEX incident_events_by_incident ON incident_events (incident_id, id);
CREATE INDEX model_ledger_by_time ON model_ledger (kind, at);
CREATE INDEX operations_by_state ON operations (state, created_at);
CREATE INDEX action_requests_by_state ON action_requests (state, created_at);
CREATE INDEX decisions_by_time ON decisions (created_at);
CREATE INDEX decisions_by_action ON decisions (action, created_at);
DELETE FROM "sqlite_sequence";
INSERT INTO "sqlite_sequence" VALUES('incident_events',1);
INSERT INTO "sqlite_sequence" VALUES('decision_chain',1);
COMMIT;
PRAGMA user_version = 8;
