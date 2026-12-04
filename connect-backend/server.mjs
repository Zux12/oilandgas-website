import http from "node:http";
import { MongoClient } from "mongodb";

const mongoUri = process.env.MONGODB_URI || "";
const dbName = "oilandgas_connect";
const port = Number(process.env.PORT || 8080);
const allowedOrigin = process.env.CONNECT_ALLOWED_ORIGIN || "https://oilandgas.eu.com";
const maxPage = 50;
if (!mongoUri) {
  console.error("MONGODB_URI missing: refusing to start public API");
  process.exit(1);
}
const client = new MongoClient(mongoUri, { serverSelectionTimeoutMS: 7000, maxPoolSize: 5 });
await client.connect();
const db = client.db(dbName);
const professionals = db.collection("professionals");
const companies = db.collection("companies");

function write(res, status, obj, origin = "") {
  const headers = {
    "Content-Type":"application/json; charset=utf-8", "Cache-Control":"no-store",
    "X-Content-Type-Options":"nosniff", "Referrer-Policy":"no-referrer",
    "Access-Control-Allow-Origin": origin === allowedOrigin ? allowedOrigin : "null",
    "Vary":"Origin",
  };
  res.writeHead(status,headers);res.end(JSON.stringify(obj));
}
function cleanQuery(value) {
  return (value || "").trim().slice(0,100);
}
function escapeRegex(value) {
  return value.replace(/[.*+?^${}()|[\]\\]/g,"\\$&");
}
function publicPerson(p) {
  return {
    id: String(p._id || p.id), name:p.name || "",
    company:p.company || "", market:p.market || "",
    role:p.role || "", discipline:p.discipline || "",
    record_type:p.record_type || "discovery_lead",
    employment_status:p.employment_status || p.role_status || "unverified",
    contact_status:p.email ? "published_email_recorded" : "email_unavailable",
    // Deliberately never expose email, phone, source URL or consent records.
  };
}
const server = http.createServer(async (req,res) => {
  const origin = req.headers.origin || "";
  if (req.method === "OPTIONS") {
    res.writeHead(204, {
      "Access-Control-Allow-Origin":origin === allowedOrigin ? allowedOrigin : "null",
      "Access-Control-Allow-Methods":"GET, OPTIONS",
      "Access-Control-Allow-Headers":"Content-Type",
      "Vary":"Origin",
    });return res.end();
  }
  if (req.method !== "GET") return write(res,405,{error:"method_not_allowed"},origin);
  let url;
  try { url = new URL(req.url || "/", "http://localhost"); }
  catch { return write(res,400,{error:"bad_request"},origin); }
  if(url.pathname === "/health") return write(res,200,{ok:true,service:"oilandgas-connect",outreach_enabled:false},origin);
  if(url.pathname === "/api/connect/professionals") {
    const limit = Math.min(maxPage,Math.max(1,parseInt(url.searchParams.get("limit") || "30",10) || 30));
    const offset = Math.max(0,Math.min(5000,parseInt(url.searchParams.get("offset") || "0",10) || 0));
    const q = cleanQuery(url.searchParams.get("q"));
    const company = cleanQuery(url.searchParams.get("company"));
    const query = {};
    if (company) query.company=company;
    if (q) query.$or=["name","company","role","discipline"].map(k=>({[k]:{$regex:escapeRegex(q),$options:"i"}}));
    try {
      const docs = await professionals.find(query,{
        projection:{name:1,company:1,market:1,role:1,discipline:1,record_type:1,employment_status:1,role_status:1,email:1}
      }).sort({company:1,name:1}).skip(offset).limit(limit).toArray();
      const total=await professionals.countDocuments(query);
      return write(res,200,{total,count:docs.length,offset,results:docs.map(publicPerson),outreach_enabled:false},origin);
    } catch {return write(res,503,{error:"database_unavailable"},origin);}
  }
  if(url.pathname === "/api/connect/summary") {
    try {
      const [professionalsCount,companiesCount]=await Promise.all([
        professionals.estimatedDocumentCount(),companies.estimatedDocumentCount()
      ]);
      return write(res,200,{professionals:professionalsCount,companies:companiesCount,outreach_enabled:false},origin);
    } catch {return write(res,503,{error:"database_unavailable"},origin);}
  }
  return write(res,404,{error:"not_found"},origin);
});
server.requestTimeout=10000;server.headersTimeout=12000;
server.listen(port,"0.0.0.0",()=>console.log("Connect read-only API listening on "+port));
