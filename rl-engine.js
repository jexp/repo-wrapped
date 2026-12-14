// In-page Relate engine for index-rl.html: opens a .rl bundle (JSON/Markdown checkpoint) with the WASM build (RelateDb.openBundle,
// ADR-0836) and builds the same payload serve_rl.py serves. Needs wasm/ (scripts/sync_wasm.sh) and window.areaOf (areas.js).
let _m=null;
async function relateWasm(){if(!_m){_m=await import("./wasm/relate.js");await _m.default()}return _m}
async function loadGraph(bytes){
const m=await relateWasm(),db=m.RelateDb.openBundle(bytes);
const q=c=>{const e=JSON.parse(db.execute(c,null));if(e.error)throw new Error(e.error);return e.rows};
const meta={};q("MATCH (m:Meta) RETURN m.key AS k, m.builtAt AS built, m.codeHead AS head, m.lastLinearSync AS sync").forEach(r=>{const o={};for(const k in r)if(k!="k"&&r[k])o[k]=r[k];meta[r.k]=o});
const prs=q("MATCH (p:PR) OPTIONAL MATCH (p)-[:AUTHORED_BY]->(a:Person) RETURN p.number AS n, p.title AS title, p.state AS state, p.isDraft AS draft, p.createdAt AS created, p.mergedAt AS merged, p.additions AS adds, p.deletions AS dels, p.changedFiles AS files, p.reviewDecision AS review, a.login AS login, a.name AS name");
const tickets=q("MATCH (t:Ticket) OPTIONAL MATCH (t)-[:ASSIGNED_TO]->(a:Person) RETURN t.identifier AS id, t.title AS title, t.state AS state, t.kind AS kind, t.area AS area, t.theme AS theme, t.createdAt AS created, t.completedAt AS completed, a.name AS assignee");
const commits={};q("MATCH (c:Commit) RETURN c.sha AS sha, c.ts AS ts, c.authorName AS who, toString(c.authorDate) AS adate, c.isAgent AS agent, c.onMain AS onMain, c.fileCount AS files").forEach(c=>commits[c.sha]={sha:c.sha.slice(0,10),ts:c.ts,who:c.who,adate:c.adate,agent:c.agent,onMain:c.onMain,files:c.files,areas:{}});
q("MATCH (c:Commit)-[r:TOUCHES]->(f:File) RETURN c.sha AS sha, f.path AS path, r.added AS a, r.removed AS d").forEach(t=>{const c=commits[t.sha];if(c){const a=window.areaOf(t.path);c.areas[a]=(c.areas[a]||0)+(t.a||0)+(t.d||0)}});
const cl=Object.values(commits),disc={};
try{q("MATCH (d:Discussion) RETURN d.id AS id, d.title AS title, d.date AS date, d.depth AS depth, d.summary AS summary, d.tool AS tool").forEach(d=>disc[d.id]=Object.assign(d,{topics:[],links:[]}));
q("MATCH (d:Discussion)-[:ABOUT]->(t:Topic) RETURN d.id AS id, t.slug AS slug, t.title AS title").forEach(x=>disc[x.id]&&disc[x.id].topics.push({slug:x.slug,title:x.title}));
q("MATCH (d:Discussion)-[r:DISCUSSES_PR|DISCUSSES_ADR|DISCUSSES_TICKET|DISCUSSES_ISSUE]->(x) RETURN d.id AS id, type(r) AS t, coalesce(x.identifier, toString(x.number)) AS ref").forEach(x=>disc[x.id]&&disc[x.id].links.push({t:x.t.replace("DISCUSSES_","").toLowerCase(),ref:x.ref}))}catch(e){}
try{db.free&&db.free()}catch(e){}
return{meta,prs,tickets,commits:cl,discussions:Object.values(disc),commitAuthors:cl.some(c=>c.who)}}
