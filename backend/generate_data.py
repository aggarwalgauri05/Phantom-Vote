"""
Generate synthetic Indian electoral data and load into TigerGraph (phantomvote).

Uses pyTigerGraph + backend/.env. Applies the same connection workarounds as test_connection.py
for TigerGraph Cloud / pyTigerGraph 2.0.1.
"""
from __future__ import annotations

import os
import random
import warnings
from datetime import date, datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv
from faker import Faker

load_dotenv(Path(__file__).resolve().parent / ".env")

import threading as _threading  # noqa: E402

from pyTigerGraph.common.base import PyTigerGraphCore  # noqa: E402
from pyTigerGraph.pyTigerGraphBase import pyTigerGraphBase  # noqa: E402
from pyTigerGraph import TigerGraphConnection  # noqa: E402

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
    self._local = _threading.local()
    self._restpp_failover_lock = _threading.Lock()
    self.restppPort = restppPort   # ← add
    self.gsPort = gsPort           # ← add
    self.sslPort = sslPort         # ← add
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
    h = (raw or "").strip().rstrip("/")
    if not h.lower().startswith(("http://", "https://")):
        h = "https://" + h.lstrip("/")
    return h


def connect() -> TigerGraphConnection:
    host = _normalize_host(os.getenv("TG_HOST", ""))
    graph = os.getenv("TG_GRAPH", "phantomvote").strip()
    username = os.getenv("TG_USERNAME", "").strip()
    password = os.getenv("TG_PASSWORD", "").strip().strip('"').strip("'")
    secret = os.getenv("TG_SECRET", "").strip()
    jwt_token = os.getenv("TG_JWT_TOKEN", "").strip()
    restpp = os.getenv("TG_RESTPP_PORT", "443").strip()
    gs = os.getenv("TG_GS_PORT", "443").strip()
    ssl_port = os.getenv("TG_SSL_PORT", "443").strip()
    tg_cloud = os.getenv("TG_TGCLOUD", "true").strip().lower() in ("1", "true", "yes")

    ctor_jwt = jwt_token if jwt_token else ""
    ctor_secret = "" if ctor_jwt else (secret if secret and not (username and password) else "")

    return TigerGraphConnection(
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


def _dt(d: date) -> str:
    return datetime(d.year, d.month, d.day, 12, 0, 0).strftime("%Y-%m-%d %H:%M:%S")


def _rand_date_between(rng: random.Random, start: date, end: date) -> str:
    delta = (end - start).days
    return _dt(start + timedelta(days=rng.randint(0, max(delta, 0))))


def _epic(rng: random.Random) -> str:
    return f"{rng.choice('ABCDEFGHIJKLMNOPQRSTUVWXYZ')}{rng.randint(10, 99)}{rng.randint(1000000000, 9999999999)}"


def main() -> None:
    rng = random.Random(42)
    fake = Faker("en_IN")
    Faker.seed(42)

    conn = connect()
    g = conn.graphname

    print(f"[1/8] Connected to graph '{g}' ({conn.getVer()})")

    constituencies = [
        ("C001", "Laxmi Nagar", "Delhi"),
        ("C002", "Patparganj", "Delhi"),
        ("C003", "Rohini", "Delhi"),
    ]
    for cid, name, state in constituencies:
        conn.upsertVertex(
            "Constituency",
            cid,
            {"name": name, "state": state},
        )
    print(f"[2/8] Upserted {len(constituencies)} constituencies (C001 clean, C002 rigged, C003 neutral).")

    pincodes = [
        ("110092", "East Delhi", "Delhi", False),
        ("110091", "East Delhi", "Delhi", False),
        ("110085", "North West Delhi", "Delhi", False),
        ("110001", "Central Delhi", "Delhi", True),
    ]
    for pc, district, state, ghost in pincodes:
        conn.upsertVertex(
            "PinCode",
            pc,
            {"district": district, "state": state},
        )
    print(f"[3/8] Upserted {len(pincodes)} pincodes (110001 = ghost).")

    booth_specs: list[tuple[str, str, str, bool]] = []
    for cid, cname, _ in constituencies:
        for b in range(1, 4):
            bid = f"{cid}_B{b:02d}"
            temporal = bid == "C002_B03"
            booth_specs.append(
                (
                    bid,
                    f"Polling Station {b} — {cname}",
                    cname,
                    temporal,
                )
            )

    for bid, bname, cname, temporal in booth_specs:
        conn.upsertVertex(
            "Booth",
            bid,
            {
                "booth_name": bname,
                "constituency": cname,
                "total_voters": 0,
                "anomaly_score": 0.85 if bid.startswith("C002_") else 0.05,
                "temporal_spike": temporal,
            },
        )
        const_id = bid.split("_B")[0]
        conn.upsertEdge(
            "Booth",
            bid,
            "Assigned_Constituency",
            "Constituency",
            const_id,
        )
    print(f"[4/8] Upserted {len(booth_specs)} booths (C002_B03 temporal_spike=True).")

    clean_booth_ids = [b[0] for b in booth_specs if b[0].startswith("C001_") or b[0].startswith("C003_")]
    c2_booth_ids = [b[0] for b in booth_specs if b[0].startswith("C002_")]
    normal_pins = ["110092", "110091", "110085"]

    voters: list[dict] = []
    addresses: dict[str, dict] = {}
    reg_edges: list[tuple[str, str]] = []
    lives_edges: list[tuple[str, str]] = []
    located_edges: list[tuple[str, str]] = []
    dup_edges: list[tuple[str, str, float]] = []

    def add_address(addr_id: str, full_address: str, pin: str, suspicious: bool, conf: float) -> None:
        if addr_id not in addresses:
            addresses[addr_id] = {
                "address": addr_id,
                "full_address": full_address,
                "pin_code": pin,
                "voter_count": 0,
                "is_suspicious": suspicious,
                "confidence_score": conf,
            }

    def bump_address(addr_id: str) -> None:
        addresses[addr_id]["voter_count"] += 1

    vid_seq = 0

    def new_voter_id() -> str:
        nonlocal vid_seq
        vid_seq += 1
        return f"V_{vid_seq:06d}"

    # --- 200 normal voters: C001 + C003 only, 2018–2023, 1–3 per address ---
    normal_left = 200
    addr_counter = 0
    while normal_left > 0:
        group = min(rng.randint(1, 3), normal_left)
        addr_counter += 1
        booth_id = rng.choice(clean_booth_ids)
        pin = rng.choice(normal_pins)
        addr_id = f"ADDR_{booth_id}_{addr_counter:04d}"
        add_address(
            addr_id,
            f"{fake.building_number()} {fake.street_name()}, {fake.city()}, Delhi — {pin}",
            pin,
            False,
            0.92,
        )
        for _ in range(group):
            vid = new_voter_id()
            added = _rand_date_between(rng, date(2018, 1, 1), date(2023, 12, 31))
            voters.append(
                {
                    "voter_id": vid,
                    "name": fake.name(),
                    "age": rng.randint(18, 75),
                    "gender": rng.choice(["Male", "Female", "Other"]),
                    "epic_number": _epic(rng),
                    "aadhaar_linked": rng.random() < 0.88,
                    "added_date": added,
                    "anomaly_score": rng.uniform(0.0, 0.15),
                }
            )
            reg_edges.append((vid, booth_id))
            lives_edges.append((vid, addr_id))
            located_edges.append((addr_id, pin))
            bump_address(addr_id)
        normal_left -= group
    n_normal_addrs = addr_counter
    print(f"[5/8] Built 200 normal voters across C001/C003 ({n_normal_addrs} addresses, 1–3 voters each).")

    # --- Mystery building: 50 ghost, same address, Oct 2023 3-day window ---
    mystery_addr = "ADDR_MYSTERY_ROOM1"
    add_address(
        mystery_addr,
        "Room 1, Mystery Building, Patparganj, Delhi",
        "110001",
        True,
        0.18,
    )
    mystery_start = date(2023, 10, 24)
    mystery_days = [mystery_start + timedelta(days=d) for d in range(3)]

    # 15 fathers + 15 sons (sons older than fathers)
    fathers: list[str] = []
    for i in range(15):
        vid = new_voter_id()
        fage = rng.randint(35, 48)
        added = _dt(rng.choice(mystery_days))
        voters.append(
            {
                "voter_id": vid,
                "name": fake.name_male(),
                "age": fage,
                "gender": "Male",
                "epic_number": _epic(rng),
                "aadhaar_linked": rng.random() < 0.25,
                "added_date": added,
                "anomaly_score": 0.72,
            }
        )
        fathers.append(vid)
        primary_booth = "C002_B01"
        reg_edges.append((vid, primary_booth))
        lives_edges.append((vid, mystery_addr))
        located_edges.append((mystery_addr, "110001"))
        bump_address(mystery_addr)

    for father_id in fathers:
        vid = new_voter_id()
        father_age = next(v["age"] for v in voters if v["voter_id"] == father_id)
        son_age = father_age + rng.randint(12, 28)
        added = _dt(rng.choice(mystery_days))
        voters.append(
            {
                "voter_id": vid,
                "name": fake.name_male(),
                "age": son_age,
                "gender": "Male",
                "epic_number": _epic(rng),
                "aadhaar_linked": False,
                "added_date": added,
                "anomaly_score": 0.95,
            }
        )
        reg_edges.append((vid, "C002_B01"))
        lives_edges.append((vid, mystery_addr))
        located_edges.append((mystery_addr, "110001"))
        bump_address(mystery_addr)
        dup_edges.append((vid, father_id, round(rng.uniform(0.88, 0.98), 4)))

    # Remaining 20 at mystery address (no father/son pair)
    for _ in range(20):
        vid = new_voter_id()
        voters.append(
            {
                "voter_id": vid,
                "name": fake.name(),
                "age": rng.randint(19, 80),
                "gender": rng.choice(["Male", "Female"]),
                "epic_number": _epic(rng),
                "aadhaar_linked": rng.random() < 0.2,
                "added_date": _dt(rng.choice(mystery_days)),
                "anomaly_score": rng.uniform(0.55, 0.9),
            }
        )
        reg_edges.append((vid, rng.choice(c2_booth_ids)))
        lives_edges.append((vid, mystery_addr))
        located_edges.append((mystery_addr, "110001"))
        bump_address(mystery_addr)

    print("[6/8] Added 50 ghost voters at Mystery Building (15 sons older than fathers, same 3-day Oct 2023 window).")

    # --- 20 ghost: registered at multiple booths simultaneously (C002) ---
    multi_pins = ["110092", "110091"]
    for m in range(20):
        vid = new_voter_id()
        addr_id = f"ADDR_C002_MULTI_{m:03d}"
        pin = rng.choice(multi_pins)
        add_address(
            addr_id,
            f"{fake.street_address()}, Patparganj, Delhi",
            pin,
            True,
            0.35,
        )
        b1, b2 = rng.sample(c2_booth_ids, 2)
        voters.append(
            {
                "voter_id": vid,
                "name": fake.name(),
                "age": rng.randint(21, 65),
                "gender": rng.choice(["Male", "Female"]),
                "epic_number": _epic(rng),
                "aadhaar_linked": False,
                "added_date": _dt(rng.choice(mystery_days)),
                "anomaly_score": 0.88,
            }
        )
        reg_edges.append((vid, b1))
        reg_edges.append((vid, b2))
        lives_edges.append((vid, addr_id))
        located_edges.append((addr_id, pin))
        bump_address(addr_id)
    print("[7/8] Added 20 ghost voters with dual Registered_At edges (two C002 booths each).")

    # --- 30 remaining ghost in C002 ---
    for m in range(30):
        vid = new_voter_id()
        addr_id = f"ADDR_C002_GHOST_{m:03d}"
        pin = rng.choice(["110092", "110091", "110001"])
        add_address(
            addr_id,
            f"{fake.street_address()}, Patparganj, Delhi",
            pin,
            pin == "110001",
            0.4 if pin == "110001" else 0.5,
        )
        voters.append(
            {
                "voter_id": vid,
                "name": fake.name(),
                "age": rng.randint(18, 70),
                "gender": rng.choice(["Male", "Female", "Other"]),
                "epic_number": _epic(rng),
                "aadhaar_linked": rng.random() < 0.15,
                "added_date": _dt(rng.choice(mystery_days)),
                "anomaly_score": rng.uniform(0.5, 0.92),
            }
        )
        reg_edges.append((vid, rng.choice(c2_booth_ids)))
        lives_edges.append((vid, addr_id))
        located_edges.append((addr_id, pin))
        bump_address(addr_id)
    print("       Added 30 additional C002 ghost voters (mostly aadhaar_linked=False).")

    assert len(voters) == 300, len(voters)

    def batched(items: list, size: int):
        for i in range(0, len(items), size):
            yield items[i : i + size]

    # Upsert addresses (unique)
    addr_rows = [
        (aid, {k: v for k, v in row.items() if k != "address"})
        for aid, row in addresses.items()
    ]
    for i, batch in enumerate(batched(addr_rows, 80), 1):
        n = conn.upsertVertices("Address", batch)
        print(f"  addresses batch {i}: accepted {n}")
    print(f"[8/8] Upserting {len(voters)} voters and edges (batched)…")

    voter_tuples = [
        (
            v["voter_id"],
            {
                "name": v["name"],
                "age": v["age"],
                "gender": v["gender"],
                "epic_number": v["epic_number"],
                "aadhaar_linked": v["aadhaar_linked"],
                "added_date": v["added_date"],
                "anomaly_score": v["anomaly_score"],
            },
        )
        for v in voters
    ]
    for i, batch in enumerate(batched(voter_tuples, 80), 1):
        n = conn.upsertVertices("Voter", batch)
        print(f"  voters batch {i}: accepted {n}")

    seen_loc: set[tuple[str, str]] = set()
    loc_batch: list = []
    for src, pin in located_edges:
        key = (src, pin)
        if key not in seen_loc:
            seen_loc.add(key)
            loc_batch.append((src, pin, {}))
    for i, batch in enumerate(batched(loc_batch, 120), 1):
        n = conn.upsertEdges(
            "Address",
            "Located_In_PinCode",
            "PinCode",
            batch,
            vertexMustExist=True,
        )
        print(f"  Located_In_PinCode batch {i}: accepted {n}")

    lives_batch = [(vid, aid, {}) for vid, aid in lives_edges]
    for i, batch in enumerate(batched(lives_batch, 120), 1):
        n = conn.upsertEdges(
            "Voter",
            "Lives_At",
            "Address",
            batch,
            vertexMustExist=True,
        )
        print(f"  Lives_At batch {i}: accepted {n}")

    reg_batch = [(vid, bid, {}) for vid, bid in reg_edges]
    for i, batch in enumerate(batched(reg_batch, 120), 1):
        n = conn.upsertEdges(
            "Voter",
            "Registered_At",
            "Booth",
            batch,
            vertexMustExist=True,
        )
        print(f"  Registered_At batch {i}: accepted {n}")

    dup_batch = [(s, f, {"similarity_score": sc}) for s, f, sc in dup_edges]
    if dup_batch:
        n = conn.upsertEdges(
            "Voter",
            "Possible_Duplicate",
            "Voter",
            dup_batch,
            vertexMustExist=True,
        )
        print(f"  Possible_Duplicate: accepted {n}")

    # Booth totals
    booth_counts: dict[str, int] = {b[0]: 0 for b in booth_specs}
    for _, bid in reg_edges:
        booth_counts[bid] = booth_counts.get(bid, 0) + 1
    for bid, bname, cname, temporal in booth_specs:
        conn.upsertVertex(
            "Booth",
            bid,
            {
                "booth_name": bname,
                "constituency": cname,
                "total_voters": booth_counts[bid],
                "anomaly_score": 0.85 if bid.startswith("C002_") else 0.05,
                "temporal_spike": temporal,
            },
        )

    vc = conn.getVertexCount("*")
    ec = conn.getEdgeCount("*")
    print("Done.")
    print(f"Vertex counts: {vc}")
    print(f"Edge counts: {ec}")
    print(f"Registered_At edge rows (incl. multi-booth): {len(reg_edges)}")


if __name__ == "__main__":
    main()
