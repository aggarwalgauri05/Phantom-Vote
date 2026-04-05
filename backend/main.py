import os
import threading
import warnings
from contextlib import asynccontextmanager
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

# ── pyTigerGraph 2.0.1 bug fix (same as test_connection.py) ──────────────
from pyTigerGraph.common.base import PyTigerGraphCore
from pyTigerGraph.pyTigerGraphBase import pyTigerGraphBase
from pyTigerGraph import TigerGraphConnection

_orig_prep_req = PyTigerGraphCore._prep_req

def _pg_base_init_fixed(self, host="http://127.0.0.1", graphname="MyGraph",
    gsqlSecret="", username="tigergraph", password="tigergraph",
    tgCloud=False, restppPort="9000", gsPort="14240", gsqlVersion="",
    version="", apiToken="", useCert=None, certPath=None, debug=None,
    sslPort="443", gcp=False, jwtToken=""):
    self._local = threading.local()
    self._restpp_failover_lock = threading.Lock()
    self.restppPort = restppPort  # ← add this line
    self.gsPort = gsPort          # ← and this
    self.sslPort = sslPort        # ← and this
    PyTigerGraphCore.__init__(self, host=host, graphname=graphname,
        gsqlSecret=gsqlSecret, username=username, password=password,
        tgCloud=tgCloud, restppPort=restppPort, gsPort=gsPort,
        gsqlVersion=gsqlVersion, version=version, apiToken=apiToken,
        useCert=useCert, certPath=certPath, debug=debug, sslPort=sslPort,
        gcp=gcp, jwtToken=jwtToken)

def _prep_req_patched(self, authMode, headers, url, method, data):
    if not hasattr(self, "_cached_token_auth"):
        PyTigerGraphCore._refresh_auth_headers(self)
    return _orig_prep_req(self, authMode, headers, url, method, data)

pyTigerGraphBase.__init__ = _pg_base_init_fixed
PyTigerGraphCore._prep_req = _prep_req_patched
# ─────────────────────────────────────────────────────────────────────────

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

def make_conn():
    host = os.getenv("TG_HOST", "").strip().rstrip("/")
    if not host.startswith(("http://", "https://")):
        host = "https://" + host
    conn = TigerGraphConnection(
        host=host,
        graphname=os.getenv("TG_GRAPH", "phantomvote"),
        username=os.getenv("TG_USERNAME", "tigergraph"),
        password=os.getenv("TG_PASSWORD", "").strip().strip('"').strip("'"),
        gsqlSecret=os.getenv("TG_SECRET", "").strip(),
        jwtToken=os.getenv("TG_JWT_TOKEN", "").strip(),
        tgCloud=True,
        restppPort="443",
        gsPort="443",
        sslPort="443",
    )
    return conn

conn = None

@asynccontextmanager
async def lifespan(app: FastAPI):
    global conn
    conn = make_conn()
    print("TigerGraph connected!")
    yield

app = FastAPI(title="PhantomVote API", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"],
                   allow_methods=["*"], allow_headers=["*"])

@app.get("/")
def root():
    return {"status": "PhantomVote API running"}

@app.get("/api/stats/overall")
def overall_stats():
    try:
        return {"success": True, "data": conn.getGraphStats()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/analysis/overcrowded")
def overcrowded(threshold: int = 20):
    try:
        result = conn.runInstalledQuery(
            "find_overcrowded_addresses", {"threshold": threshold})
        return {"success": True, "data": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/analysis/impossible-families")
def impossible_families():
    try:
        return {"success": True, "data": conn.runInstalledQuery("find_impossible_families")}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/analysis/temporal-spikes")
def temporal_spikes():
    try:
        return {"success": True, "data": conn.runInstalledQuery("find_temporal_spikes")}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/analysis/duplicates")
def duplicates():
    try:
        return {"success": True, "data": conn.runInstalledQuery("find_duplicate_registrations")}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/analysis/pagerank")
def pagerank():
    try:
        return {"success": True, "data": conn.runInstalledQuery("rank_suspicious_addresses")}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/constituency/{name}/summary")
def constituency_summary(name: str):
    try:
        return {"success": True, "data": conn.runInstalledQuery(
            "constituency_summary", {"const_name": name})}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/graph/network/{constituency}")
def graph_network(constituency: str):
    try:
        booths = conn.getVertices("Booth", where=f'constituency=="{constituency}"')
        nodes, edges, seen = [], [], set()
        for b in booths:
            bid = b["v_id"]
            a = b["attributes"]
            flagged = a.get("anomaly_score", 0) > 30 or a.get("temporal_spike", False)
            nodes.append({"id": bid, "type": "booth",
                          "label": a.get("booth_name", bid),
                          "anomaly_score": a.get("anomaly_score", 0),
                          "flagged": flagged})
            seen.add(bid)
            for e in conn.getEdges("Booth", bid, "Registered_At")[:25]:
                vid = e["to_id"]
                if vid not in seen:
                    try:
                        v = conn.getVerticesById("Voter", vid)
                        if v:
                            va = v[0]["attributes"]
                            nodes.append({"id": vid, "type": "voter",
                                "label": va.get("name", vid),
                                "age": va.get("age", 0),
                                "anomaly_score": va.get("anomaly_score", 0),
                                "aadhaar": va.get("aadhaar_linked", True),
                                "flagged": va.get("anomaly_score", 0) > 20})
                    except:
                        pass
                    seen.add(vid)
                edges.append({"source": bid, "target": vid, "type": "registered_at"})
        return {"success": True, "nodes": nodes, "edges": edges}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
