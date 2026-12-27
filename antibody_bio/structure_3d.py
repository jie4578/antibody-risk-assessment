"""Pure-Python + NumPy 3D Antibody Structure Analyzer (PDB / mmCIF, rSASA & SAP).

Zero BioPython / FreeSASA / C-compiler dependencies (runs cleanly on Windows):
  1. Parses standard PDB (.pdb/.ent) and mmCIF (.cif/.mmcif) coordinate files.
  2. Automatically detects antibody VH and VL chains via IMGT conserved anchors.
  3. Computes atomic & per-residue Solvent Accessible Surface Area (SASA) via
     vectorized Shrake-Rupley golden-spiral sphere sampling + Tien et al. (2013)
     theoretical MaxASA -> relative solvent accessibility rSASA (0..100%).
  4. Filters 1D sequence liabilities into EXPOSED / PARTIAL / BURIED so wet-lab
     researchers stop wasting mutagenesis cycles on buried false positives.
  5. Computes 3D Spatial Aggregation Propensity (SAP, Chennamsetty et al. PNAS
     2009) and 3D CDR surface charge patches within physical Ångström radii.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from pathlib import Path
import shlex
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from .liabilities import LiabilityHit, scan_chain_liabilities
from .numbering import ChainSegmentation, segment_antibody_chain

AA3_TO_1: Dict[str, str] = {
    "ALA": "A", "ARG": "R", "ASN": "N", "ASP": "D", "CYS": "C",
    "GLU": "E", "GLN": "Q", "GLY": "G", "HIS": "H", "ILE": "I",
    "LEU": "L", "LYS": "K", "MET": "M", "MSE": "M", "PHE": "F",
    "PRO": "P", "SER": "S", "THR": "T", "TRP": "W", "TYR": "Y",
    "VAL": "V",
}

# Bondi / ProtOr heavy-atom van der Waals radii (Å)
VDW_RADIUS: Dict[str, float] = {
    "C": 1.70, "N": 1.55, "O": 1.52, "S": 1.80, "P": 1.80, "SE": 1.90,
}

# Tien et al. (2013) theoretical max ASA in Gly-X-Gly tripeptide (Å^2)
MAX_ASA_TIEN: Dict[str, float] = {
    "A": 129.0, "R": 274.0, "N": 195.0, "D": 193.0, "C": 167.0,
    "E": 223.0, "Q": 225.0, "G": 104.0, "H": 224.0, "I": 197.0,
    "L": 201.0, "K": 236.0, "M": 224.0, "F": 240.0, "P": 159.0,
    "S": 155.0, "T": 172.0, "W": 285.0, "Y": 263.0, "V": 174.0,
}

# Black & Mould (1991) hydrophobicity centered at Gly=0 (Chennamsetty SAP convention)
BLACK_MOULD_CENTERED: Dict[str, float] = {
    "F": 0.499, "L": 0.442, "I": 0.442, "Y": 0.379, "W": 0.377,
    "V": 0.324, "M": 0.237, "P": 0.210, "C": 0.179, "A": 0.115,
    "G": 0.000, "T": -0.051, "S": -0.142, "K": -0.218, "Q": -0.250,
    "N": -0.265, "H": -0.336, "E": -0.458, "D": -0.473, "R": -0.501,
}

FORMAL_CHARGE_PH74: Dict[str, float] = {
    "K": 1.0, "R": 1.0, "H": 0.1, "D": -1.0, "E": -1.0,
}

BACKBONE_ATOMS = frozenset({"N", "CA", "C", "O", "OXT"})


@dataclass(frozen=True)
class AtomRecord:
    chain_id: str
    resseq: str
    icode: str
    resname: str
    aa: str
    atom_name: str
    element: str
    coord: Tuple[float, float, float]


@dataclass(frozen=True)
class Residue3D:
    chain_id: str
    seq_index: int        # 1-based index along chain sequence
    pdb_resnum: str       # e.g. "55" or "100A"
    aa: str
    region: str           # IMGT FR1/CDR1/.../UNSEGMENTED
    sasa: float           # Å^2
    rsasa: float          # 0.0..1.0
    exposure: str         # "exposed" | "partial" | "buried"
    sap_score: float
    charge_patch_10a: float
    centroid: Tuple[float, float, float]

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class Liability3D:
    liability: LiabilityHit
    pdb_chain: str
    pdb_resnum: str
    rsasa: float
    exposure: str         # "exposed" | "partial" | "buried"
    sap_score: float
    priority_3d: str      # "高优先(表面暴露)" | "中优先(部分暴露)" | "低优先(内部埋藏，可能为1D假阳性)"

    def to_dict(self) -> Dict[str, object]:
        d = self.liability.to_dict()
        d.update({
            "pdb_chain": self.pdb_chain,
            "pdb_resnum": self.pdb_resnum,
            "rsasa": self.rsasa,
            "exposure": self.exposure,
            "sap_score": self.sap_score,
            "priority_3d": self.priority_3d,
        })
        return d


@dataclass(frozen=True)
class StructureAnalysis3D:
    source_name: str
    vh_pdb_chain: Optional[str]
    vl_pdb_chain: Optional[str]
    atom_count: int
    residue_count: int
    cdr_positive_sap_sum: float
    cdr_max_sap: float
    cdr_max_sap_residue: str
    cdr_max_pos_charge_patch: float
    cdr_min_neg_charge_patch: float
    exposed_liability_count: int
    buried_liability_count: int
    liabilities_3d: Tuple[Liability3D, ...]
    residues: Tuple[Residue3D, ...]
    top_sap_hotspots: Tuple[Residue3D, ...]
    warnings: Tuple[str, ...] = ()

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


def _infer_element(atom_name: str, element_col: str) -> str:
    el = element_col.strip().upper()
    if el:
        return el
    cleaned = "".join(ch for ch in atom_name.strip().upper() if ch.isalpha())
    return cleaned[:1] if cleaned else "C"


def parse_pdb_atoms(text: str) -> List[AtomRecord]:
    """Parse heavy protein atoms from model 1 of a PDB text."""
    atoms: List[AtomRecord] = []
    seen_model = False
    for line in text.splitlines():
        rec = line[:6].strip()
        if rec == "MODEL":
            if seen_model:
                break
            seen_model = True
            continue
        if rec == "ENDMDL" and seen_model:
            break
        if rec not in ("ATOM", "HETATM"):
            continue
        resname = line[17:20].strip().upper()
        aa = AA3_TO_1.get(resname)
        if aa is None:
            continue
        if rec == "HETATM" and resname != "MSE":
            continue
        altloc = line[16:17]
        if altloc not in ("", " ", "A"):
            continue
        atom_name = line[12:16].strip()
        element = _infer_element(atom_name, line[76:78] if len(line) >= 78 else "")
        if element in ("H", "D"):
            continue
        chain_id = line[21:22].strip() or "_"
        resseq = line[22:26].strip()
        icode = line[26:27].strip()
        try:
            x = float(line[30:38])
            y = float(line[38:46])
            z = float(line[46:54])
        except ValueError:
            continue
        atoms.append(AtomRecord(chain_id, resseq, icode, resname, aa, atom_name, element, (x, y, z)))
    return atoms


def parse_mmcif_atoms(text: str) -> List[AtomRecord]:
    """Parse heavy protein atoms from model 1 of an mmCIF file."""
    lines = text.splitlines()
    atoms: List[AtomRecord] = []
    i = 0
    n = len(lines)
    while i < n:
        if lines[i].strip() == "loop_":
            i += 1
            cols: List[str] = []
            while i < n and lines[i].lstrip().startswith("_"):
                cols.append(lines[i].strip())
                i += 1
            if any(c.startswith("_atom_site.") for c in cols):
                idx = {c: pos for pos, c in enumerate(cols)}
                c_group = idx.get("_atom_site.group_PDB")
                c_chain = idx.get("_atom_site.auth_asym_id", idx.get("_atom_site.label_asym_id"))
                c_seq = idx.get("_atom_site.auth_seq_id", idx.get("_atom_site.label_seq_id"))
                c_ins = idx.get("_atom_site.pdbx_PDB_ins_code")
                c_comp = idx.get("_atom_site.auth_comp_id", idx.get("_atom_site.label_comp_id"))
                c_atom = idx.get("_atom_site.auth_atom_id", idx.get("_atom_site.label_atom_id"))
                c_alt = idx.get("_atom_site.label_alt_id")
                c_el = idx.get("_atom_site.type_symbol")
                c_model = idx.get("_atom_site.pdbx_PDB_model_num")
                c_x = idx.get("_atom_site.Cartn_x")
                c_y = idx.get("_atom_site.Cartn_y")
                c_z = idx.get("_atom_site.Cartn_z")
                if None in (c_chain, c_seq, c_comp, c_atom, c_x, c_y, c_z):
                    break
                first_model: Optional[str] = None
                while i < n:
                    raw = lines[i].strip()
                    if not raw or raw.startswith("#"):
                        i += 1
                        continue
                    if raw.startswith(("_", "loop_", "data_")):
                        break
                    try:
                        toks = shlex.split(raw)
                    except ValueError:
                        toks = raw.split()
                    i += 1
                    if len(toks) < len(cols):
                        continue
                    if c_model is not None:
                        mnum = toks[c_model]
                        if first_model is None:
                            first_model = mnum
                        elif mnum != first_model:
                            continue
                    grp = toks[c_group].upper() if c_group is not None else "ATOM"
                    resname = toks[c_comp].upper()
                    aa = AA3_TO_1.get(resname)
                    if aa is None or (grp == "HETATM" and resname != "MSE"):
                        continue
                    if c_alt is not None and toks[c_alt] not in (".", "?", "A"):
                        continue
                    atom_name = toks[c_atom]
                    el = _infer_element(atom_name, toks[c_el] if c_el is not None else "")
                    if el in ("H", "D"):
                        continue
                    ins = toks[c_ins] if c_ins is not None else ""
                    if ins in (".", "?"):
                        ins = ""
                    try:
                        x, y, z = float(toks[c_x]), float(toks[c_y]), float(toks[c_z])
                    except ValueError:
                        continue
                    atoms.append(AtomRecord(toks[c_chain], toks[c_seq], ins, resname, aa, atom_name, el, (x, y, z)))
                break
        else:
            i += 1
    return atoms


def load_structure_atoms(path: str | Path) -> List[AtomRecord]:
    p = Path(path)
    text = p.read_text(encoding="utf-8", errors="replace")
    if p.suffix.lower() in (".cif", ".mmcif") or "_atom_site." in text[:8000]:
        return parse_mmcif_atoms(text)
    return parse_pdb_atoms(text)


def _golden_sphere(n_points: int = 92) -> np.ndarray:
    """Uniformly distributed unit sphere points via Fibonacci golden spiral."""
    idx = np.arange(n_points, dtype=np.float64) + 0.5
    phi = np.arccos(1.0 - 2.0 * idx / n_points)
    theta = math.pi * (1.0 + math.sqrt(5.0)) * idx
    x = np.sin(phi) * np.cos(theta)
    y = np.sin(phi) * np.sin(theta)
    z = np.cos(phi)
    return np.stack([x, y, z], axis=1)


def compute_atomic_sasa(coords: np.ndarray, radii: np.ndarray, *, probe: float = 1.40, n_points: int = 92) -> np.ndarray:
    """Vectorized Shrake-Rupley atomic SASA (Å^2) using pure NumPy."""
    n = len(coords)
    if n == 0:
        return np.zeros(0, dtype=np.float64)
    sphere = _golden_sphere(n_points)
    r_ext = radii + probe
    r_ext_sq = r_ext * r_ext

    # Pairwise distance matrix (fast for Fv ~1,600-2,000 heavy atoms)
    diff = coords[:, None, :] - coords[None, :, :]
    dist_sq = np.einsum("ijk,ijk->ij", diff, diff)
    cutoff = r_ext[:, None] + r_ext[None, :]
    adj = (dist_sq < (cutoff * cutoff))
    np.fill_diagonal(adj, False)

    sasa = np.zeros(n, dtype=np.float64)
    area_factor = 4.0 * math.pi / n_points

    for i in range(n):
        nbrs = np.flatnonzero(adj[i])
        if nbrs.size == 0:
            sasa[i] = 4.0 * math.pi * r_ext_sq[i]
            continue
        pts = coords[i] + r_ext[i] * sphere  # (P, 3)
        # Check distance from all sphere points of atom i to each neighbor atom j
        d_vec = pts[:, None, :] - coords[nbrs][None, :, :]  # (P, K, 3)
        d2 = np.einsum("pki,pki->pk", d_vec, d_vec)
        buried = np.any(d2 < r_ext_sq[nbrs][None, :], axis=1)
        exposed_count = n_points - int(np.count_nonzero(buried))
        sasa[i] = area_factor * r_ext_sq[i] * exposed_count
    return sasa


def _group_chains(atoms: Sequence[AtomRecord]) -> Dict[str, List[Tuple[str, str, List[AtomRecord]]]]:
    """Group atoms into {chain_id: [(pdb_resnum, aa, [atoms...]), ...]} preserving order."""
    chains: Dict[str, List[Tuple[str, str, List[AtomRecord]]]] = {}
    res_lookup: Dict[Tuple[str, str, str], int] = {}
    for a in atoms:
        key = (a.chain_id, a.resseq, a.icode)
        if a.chain_id not in chains:
            chains[a.chain_id] = []
        if key not in res_lookup:
            res_lookup[key] = len(chains[a.chain_id])
            chains[a.chain_id].append((f"{a.resseq}{a.icode}", a.aa, [a]))
        else:
            chains[a.chain_id][res_lookup[key]][2].append(a)
    return chains


def _exposure_label(rsasa: float) -> str:
    if rsasa >= 0.25:
        return "exposed"
    if rsasa >= 0.10:
        return "partial"
    return "buried"


def _priority_3d_label(exposure: str, in_cdr: bool) -> str:
    if exposure == "exposed":
        return "高优先（表面暴露）" if in_cdr else "中优先（框架暴露）"
    if exposure == "partial":
        return "中优先（部分暴露）"
    return "低优先（内部埋藏，可能为 1D 假阳性）"


def analyze_antibody_structure(
    path: str | Path,
    *,
    vh_chain_id: Optional[str] = None,
    vl_chain_id: Optional[str] = None,
    sap_radius: float = 5.0,
    charge_radius: float = 10.0,
    n_sphere_points: int = 92,
) -> StructureAnalysis3D:
    """Run full 3D Fv analysis: auto VH/VL detection, rSASA, 3D liability filtering, and SAP."""
    p = Path(path)
    atoms = load_structure_atoms(p)
    if not atoms:
        raise ValueError(f"结构文件未解析出有效蛋白重原子: {p.name}")

    chains = _group_chains(atoms)
    segs: Dict[str, ChainSegmentation] = {}
    for cid, res_list in chains.items():
        seq = "".join(aa for _, aa, _ in res_list)
        # Trim C-terminal constant region if full Fab (>140 aa) so IMGT V-domain anchors match cleanly
        v_seq = seq[:135] if len(seq) > 140 else seq
        segs[cid] = segment_antibody_chain(v_seq)

    # Pick VH and VL chains automatically if not explicitly provided
    detected_vh = vh_chain_id
    detected_vl = vl_chain_id
    if detected_vh is None:
        for cid, seg in segs.items():
            if seg.segmented and seg.chain_family == "HEAVY":
                detected_vh = cid
                break
    if detected_vl is None:
        for cid, seg in segs.items():
            if seg.segmented and seg.chain_family == "LIGHT" and cid != detected_vh:
                detected_vl = cid
                break

    selected_chains = [cid for cid in (detected_vh, detected_vl) if cid is not None and cid in chains]
    warnings: List[str] = []
    if not selected_chains:
        # Fallback: analyze first 2 chains anyway so non-standard structures still get SASA
        selected_chains = list(chains.keys())[:2]
        warnings.append("未自动检出标准 VH/VL 链，已按结构前两条蛋白链计算 SASA。")

    # Keep only V-domain residues (up to FR4 end if segmented, else full chain) for Fv SASA/SAP
    fv_residues: List[Tuple[str, int, str, str, str, List[AtomRecord]]] = []
    chain_v_segs: Dict[str, ChainSegmentation] = {}
    for cid in selected_chains:
        res_list = chains[cid]
        seg = segs[cid]
        v_len = len(seg.sequence) if seg.segmented else len(res_list)
        chain_v_segs[cid] = seg
        for idx0, (pdb_num, aa, r_atoms) in enumerate(res_list[:v_len]):
            region = seg.region_at(idx0 + 1) if seg.segmented else "UNSEGMENTED"
            fv_residues.append((cid, idx0 + 1, pdb_num, aa, region, r_atoms))

    # Build flat atom arrays for Shrake-Rupley SASA
    flat_coords: List[Tuple[float, float, float]] = []
    flat_radii: List[float] = []
    res_atom_slices: List[Tuple[int, int]] = []
    for _, _, _, _, _, r_atoms in fv_residues:
        start = len(flat_coords)
        for a in r_atoms:
            flat_coords.append(a.coord)
            flat_radii.append(VDW_RADIUS.get(a.element, 1.70))
        res_atom_slices.append((start, len(flat_coords)))

    coords_arr = np.asarray(flat_coords, dtype=np.float64)
    radii_arr = np.asarray(flat_radii, dtype=np.float64)
    atom_sasa = compute_atomic_sasa(coords_arr, radii_arr, n_points=n_sphere_points)

    # Compute per-residue SASA, rSASA, and sidechain/heavy centroid
    n_res = len(fv_residues)
    res_sasa = np.zeros(n_res, dtype=np.float64)
    res_rsasa = np.zeros(n_res, dtype=np.float64)
    centroids = np.zeros((n_res, 3), dtype=np.float64)
    hydro_vals = np.zeros(n_res, dtype=np.float64)
    charge_vals = np.zeros(n_res, dtype=np.float64)

    for idx, (_, _, _, aa, _, r_atoms) in enumerate(fv_residues):
        s0, s1 = res_atom_slices[idx]
        sasa_val = float(atom_sasa[s0:s1].sum())
        max_asa = MAX_ASA_TIEN.get(aa, 180.0)
        res_sasa[idx] = sasa_val
        res_rsasa[idx] = min(1.0, max(0.0, sasa_val / max_asa))
        sc_coords = [a.coord for a in r_atoms if a.atom_name not in BACKBONE_ATOMS]
        pts = np.asarray(sc_coords if sc_coords else [a.coord for a in r_atoms], dtype=np.float64)
        centroids[idx] = pts.mean(axis=0)
        hydro_vals[idx] = BLACK_MOULD_CENTERED.get(aa, 0.0)
        charge_vals[idx] = FORMAL_CHARGE_PH74.get(aa, 0.0)

    # Compute 3D spatial SAP (5Å) and 3D Charge Patch (10Å) via residue centroid distances
    cdiff = centroids[:, None, :] - centroids[None, :, :]
    cdist = np.sqrt(np.einsum("ijk,ijk->ij", cdiff, cdiff))
    sap_mask = cdist <= sap_radius
    chg_mask = cdist <= charge_radius

    sap_scores = (sap_mask @ (res_rsasa * hydro_vals))
    charge_patches = (chg_mask @ (res_rsasa * charge_vals))

    residues_3d: List[Residue3D] = []
    res_by_chain_pos: Dict[Tuple[str, int], Residue3D] = {}
    for idx, (cid, seq_idx, pdb_num, aa, region, _) in enumerate(fv_residues):
        r3d = Residue3D(
            chain_id=cid,
            seq_index=seq_idx,
            pdb_resnum=pdb_num,
            aa=aa,
            region=region,
            sasa=round(float(res_sasa[idx]), 2),
            rsasa=round(float(res_rsasa[idx]), 3),
            exposure=_exposure_label(float(res_rsasa[idx])),
            sap_score=round(float(sap_scores[idx]), 3),
            charge_patch_10a=round(float(charge_patches[idx]), 3),
            centroid=tuple(round(float(v), 2) for v in centroids[idx]),
        )
        residues_3d.append(r3d)
        res_by_chain_pos[(cid, seq_idx)] = r3d

    # Map 1D v3 liabilities onto 3D exposure & SAP
    liab_3d: List[Liability3D] = []
    for cid in selected_chains:
        role = "VH" if cid == detected_vh else ("VL" if cid == detected_vl else cid)
        hits = scan_chain_liabilities(chain_v_segs[cid], chain_label=role)
        for hit in hits:
            r3d = res_by_chain_pos.get((cid, hit.start))
            if r3d is None:
                continue
            liab_3d.append(
                Liability3D(
                    liability=hit,
                    pdb_chain=cid,
                    pdb_resnum=r3d.pdb_resnum,
                    rsasa=r3d.rsasa,
                    exposure=r3d.exposure,
                    sap_score=r3d.sap_score,
                    priority_3d=_priority_3d_label(r3d.exposure, hit.in_cdr),
                )
            )

    cdr_res = [r for r in residues_3d if r.region in ("CDR1", "CDR2", "CDR3")]
    pool = cdr_res if cdr_res else residues_3d
    pos_sap_sum = round(sum(r.sap_score for r in pool if r.sap_score > 0), 3)
    max_sap_res = max(pool, key=lambda r: r.sap_score)
    max_pos_chg = round(max(r.charge_patch_10a for r in pool), 3)
    min_neg_chg = round(min(r.charge_patch_10a for r in pool), 3)
    top_sap = tuple(sorted(pool, key=lambda r: r.sap_score, reverse=True)[:5])

    exposed_cnt = sum(1 for item in liab_3d if item.exposure == "exposed")
    buried_cnt = sum(1 for item in liab_3d if item.exposure == "buried")

    return StructureAnalysis3D(
        source_name=p.name,
        vh_pdb_chain=detected_vh,
        vl_pdb_chain=detected_vl,
        atom_count=len(coords_arr),
        residue_count=n_res,
        cdr_positive_sap_sum=pos_sap_sum,
        cdr_max_sap=max_sap_res.sap_score,
        cdr_max_sap_residue=f"{max_sap_res.chain_id}:{max_sap_res.aa}{max_sap_res.pdb_resnum}({max_sap_res.region})",
        cdr_max_pos_charge_patch=max_pos_chg,
        cdr_min_neg_charge_patch=min_neg_chg,
        exposed_liability_count=exposed_cnt,
        buried_liability_count=buried_cnt,
        liabilities_3d=tuple(liab_3d),
        residues=tuple(residues_3d),
        top_sap_hotspots=top_sap,
        warnings=tuple(warnings),
    )
