"""Test TigerGraph Cloud connection using pyTigerGraph."""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# Load .env from this directory
load_dotenv(Path(__file__).resolve().parent / ".env")

import threading
import warnings

from pyTigerGraph.common.base import PyTigerGraphCore  # noqa: E402
from pyTigerGraph.pyTigerGraphBase import pyTigerGraphBase  # noqa: E402
from pyTigerGraph import TigerGraphConnection  # noqa: E402

# pyTigerGraph 2.0.1 bugs: (1) PyTigerGraphCore pings tgcloud before _refresh_auth_headers;
# (2) pyTigerGraphBase sets _local only after PyTigerGraphCore.__init__, but the ping uses _get.
_orig_prep_req = PyTigerGraphCore._prep_req


def _pg_base_init_fixed(
    self,
    host: str = "http://127.0.0.1",
    graphname: str = "MyGraph",
    gsqlSecret: str = "",
    username: str = "tigergraph",
    password: str = "tigergraph",
    tgCloud: bool = False,
    restppPort="9000",
    gsPort="14240",
    gsqlVersion: str = "",
    version: str = "",
    apiToken: str = "",
    useCert=None,
    certPath=None,
    debug=None,
    sslPort="443",
    gcp: bool = False,
    jwtToken: str = "",
):
    self._local = threading.local()
    self._restpp_failover_lock = threading.Lock()
    PyTigerGraphCore.__init__(
        self,
        host=host,
        graphname=graphname,
        gsqlSecret=gsqlSecret,
        username=username,
        password=password,
        tgCloud=tgCloud,
        restppPort=restppPort,
        gsPort=gsPort,
        gsqlVersion=gsqlVersion,
        version=version,
        apiToken=apiToken,
        useCert=useCert,
        certPath=certPath,
        debug=debug,
        sslPort=sslPort,
        gcp=gcp,
        jwtToken=jwtToken,
    )
    if graphname == "MyGraph":
        warnings.warn(
            "The default graphname 'MyGraph' is deprecated. Please explicitly specify your graph name.",
            DeprecationWarning,
            stacklevel=2,
        )


def _prep_req_patched(self, authMode, headers, url, method, data):
    if not hasattr(self, "_cached_token_auth"):
        PyTigerGraphCore._refresh_auth_headers(self)
    return _orig_prep_req(self, authMode, headers, url, method, data)


pyTigerGraphBase.__init__ = _pg_base_init_fixed
PyTigerGraphCore._prep_req = _prep_req_patched


def _normalize_host(raw: str) -> str:
    """pyTigerGraph requires host with http:// or https:// (see TigerGraphException E-0003)."""
    h = (raw or "").strip().rstrip("/")
    if not h.lower().startswith(("http://", "https://")):
        h = "https://" + h.lstrip("/")
    return h


def main() -> int:
    host = _normalize_host(os.getenv("TG_HOST", ""))
    graph = os.getenv("TG_GRAPH", "").strip()
    username = os.getenv("TG_USERNAME", "").strip()
    password = os.getenv("TG_PASSWORD", "").strip().strip('"').strip("'")
    secret = os.getenv("TG_SECRET", "").strip()
    jwt_token = os.getenv("TG_JWT_TOKEN", "").strip()
    restpp = os.getenv("TG_RESTPP_PORT", "443").strip()
    gs = os.getenv("TG_GS_PORT", "443").strip()
    ssl_port = os.getenv("TG_SSL_PORT", "443").strip()
    tg_cloud = os.getenv("TG_TGCLOUD", "true").strip().lower() in ("1", "true", "yes")

    if not host or not graph:
        print("Missing TG_HOST or TG_GRAPH in .env", file=sys.stderr)
        return 1

    # Auth: JWT (Bearer) if set; else GSQL secret; else username/password.
    ctor_jwt = jwt_token if jwt_token else ""
    ctor_secret = "" if ctor_jwt else (secret if secret and not (username and password) else "")

    try:
        conn = TigerGraphConnection(
            host=host,
            graphname=graph,
            username=username,
            password=password,
            gsqlSecret=ctor_secret,
            jwtToken=ctor_jwt,
            tgCloud=tg_cloud,
            restppPort=restpp,
            gsPort=gs,
            sslPort=ssl_port,
        )
        conn.getVer()
        vertex_count = conn.getVertexCount("*")
        edge_count = conn.getEdgeCount("*")
        print("Connected successfully")
        print(f"Graph: {graph}")
        print(f"Vertex count (all types): {vertex_count}")
        print(f"Edge count by type: {edge_count}")
    except Exception as e:
        print(str(e), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
