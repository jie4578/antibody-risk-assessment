"""Zero-shot ESM2 Masked Marginal mutation tolerance scoring & liability de-risking.

Method (Meier et al., NeurIPS 2021 / ProteinGym zero-shot baseline):
    For a mutation wt -> mut at 1-based residue index i, mask position i in
    the sequence and compute log-probabilities from ESM2's Masked LM head:

        LLR(wt -> mut) = log P(x_i = mut | x_{\\i}) - log P(x_i = wt | x_{\\i})

    - LLR >= 0 or near 0: evolutionarily favorable / conservative substitution.
    - Strongly negative LLR (e.g. < -4): conserved site; high folding/stability risk.

Scientific boundary:
    Zero-shot LLR captures general protein/Ig evolutionary & folding tolerance
    across natural sequences. It does NOT see the antigen and therefore does NOT
    predict antigen-specific binding affinity (ddG). Wet-lab validation is required.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
import os
import re
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from .biophysics import gravy, isoelectric_point, net_charge
from .liabilities import LiabilityHit, analyze_chain_v3
from .numbering import VALID_AA

CANONICAL_AAS = "ACDEFGHIKLMNPQRSTVWY"
DEFAULT_ESM2_MODEL = "facebook/esm2_t30_150M_UR50D"
DEFAULT_ESM2_REVISION = "a695f6045e2e32885fa60af20c13cb35398ce30c"

_MUT_RE = re.compile(r"^([A-Za-z])(\d+)([A-Za-z])$")

# Type alias for injectable log-prob provider (used for fast offline tests)
# Signature: (sequence, positions_1based) -> {pos_1based: {aa: log_prob}}
LogProbProvider = Callable[[str, Sequence[int]], Dict[int, Dict[str, float]]]


@dataclass(frozen=True)
class ParsedMutation:
    wt: str
    position: int  # 1-based
    mut: str

    @property
    def label(self) -> str:
        return f"{self.wt}{self.position}{self.mut}"


@dataclass(frozen=True)
class SiteProfile:
    """ESM2 evolutionary conservation & all-20-AA log-likelihood profile at one site."""

    position: int              # 1-based
    wt: str
    region: str
    wt_log_prob: float
    wt_prob: float
    wt_rank: int               # 1 = most likely AA at this position
    entropy_bits: float        # Shannon entropy in bits (0 = fully conserved, 4.32 = uniform)
    llrs: Dict[str, float]     # aa -> LLR(wt -> aa)


@dataclass(frozen=True)
class MutationScore:
    """Zero-shot LLR score for a single- or multi-point mutation."""

    mutations: Tuple[str, ...]
    mutant_sequence: str
    total_llr: float
    per_site_llr: Dict[str, float]
    tolerance_tier: str        # "favorable" | "neutral" | "caution" | "deleterious"
    delta_net_charge_ph74: float
    delta_pi: float
    delta_gravy: float
    scientific_note: str = (
        "ESM2 零样本 LLR 反映进化保守性与自身折叠耐受度，不包含抗原信息，不直接预测抗原结合亲和力（ΔΔG）。"
    )

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class DeRiskingCandidate:
    """One candidate single-point substitution evaluated for liability de-risking."""

    mutation: str
    position: int
    wt: str
    mut: str
    region: str
    llr: float
    tolerance_tier: str
    site_entropy_bits: float
    target_resolved: bool
    new_liabilities: Tuple[str, ...]
    clean_derisk: bool          # target_resolved AND no new high/medium liability introduced
    delta_net_charge_ph74: float
    delta_gravy: float
    mutant_sequence: str

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


def parse_mutations(mutation_spec: str, sequence: str) -> Tuple[ParsedMutation, ...]:
    """Parse one or more comma/slash/space-separated mutations (e.g. 'N55Q' or 'N55Q,G56A')."""
    seq = str(sequence or "").strip().upper()
    tokens = [t for t in re.split(r"[\s,;/+]+", str(mutation_spec or "").strip()) if t]
    if not tokens:
        raise ValueError("突变表达式为空，请使用如 N55Q 的格式")

    parsed: List[ParsedMutation] = []
    seen_pos = set()
    for tok in tokens:
        m = _MUT_RE.match(tok)
        if m is None:
            raise ValueError(f"突变格式无效: {tok}，请使用如 N55Q 的格式")
        wt, pos, mut = m.group(1).upper(), int(m.group(2)), m.group(3).upper()
        if wt not in VALID_AA or mut not in VALID_AA:
            raise ValueError(f"包含非标准氨基酸: {tok}")
        if pos < 1 or pos > len(seq):
            raise ValueError(f"位置 {pos} 超出序列长度 {len(seq)}")
        if seq[pos - 1] != wt:
            raise ValueError(f"位置 {pos} 实际残基为 {seq[pos - 1]}，与输入的 {wt} 不符")
        if pos in seen_pos:
            raise ValueError(f"同一位置 {pos} 不能重复突变")
        seen_pos.add(pos)
        parsed.append(ParsedMutation(wt=wt, position=pos, mut=mut))
    return tuple(parsed)


def apply_mutations(sequence: str, mutations: Sequence[ParsedMutation]) -> str:
    chars = list(sequence.strip().upper())
    for mut in mutations:
        chars[mut.position - 1] = mut.mut
    return "".join(chars)


def classify_llr(llr: float) -> str:
    """Coarse, interpretable tolerance buckets for research review (not hard cutoffs)."""
    if llr >= 0.0:
        return "favorable"
    if llr >= -2.0:
        return "neutral"
    if llr >= -4.5:
        return "caution"
    return "deleterious"


def _shannon_entropy_bits(log_probs_20: Dict[str, float]) -> float:
    """Normalized 20-AA Shannon entropy in bits."""
    # Renormalize strictly across the 20 canonical amino acids
    max_lp = max(log_probs_20.values())
    weights = {aa: math.exp(lp - max_lp) for aa, lp in log_probs_20.items()}
    total = sum(weights.values())
    if total <= 0:
        return 0.0
    ent = 0.0
    for w in weights.values():
        p = w / total
        if p > 0.0:
            ent -= p * math.log2(p)
    return round(ent, 3)


class ESM2MutationScorer:
    """Lazy-loading local ESM2 MaskedLM scorer for zero-shot mutation tolerance."""

    def __init__(
        self,
        model_name: str = DEFAULT_ESM2_MODEL,
        revision: str = DEFAULT_ESM2_REVISION,
        *,
        local_files_only: bool = True,
        batch_size: int = 16,
        log_prob_provider: Optional[LogProbProvider] = None,
    ) -> None:
        self.model_name = model_name
        self.revision = revision
        self.local_files_only = local_files_only
        self.batch_size = max(1, int(batch_size))
        self._provider = log_prob_provider
        self._tokenizer = None
        self._model = None
        self._device = None
        self._aa_token_ids: Dict[str, int] = {}

    def _ensure_loaded(self) -> None:
        if self._model is not None:
            return
        # Guard common Windows Anaconda OpenMP duplicate-library abort
        os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
        import torch
        from transformers import AutoModelForMaskedLM, AutoTokenizer

        self._tokenizer = AutoTokenizer.from_pretrained(
            self.model_name,
            revision=self.revision,
            local_files_only=self.local_files_only,
        )
        self._model = AutoModelForMaskedLM.from_pretrained(
            self.model_name,
            revision=self.revision,
            local_files_only=self.local_files_only,
        )
        self._model.eval()
        self._device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self._model.to(self._device)
        self._aa_token_ids = {
            aa: int(self._tokenizer.convert_tokens_to_ids(aa)) for aa in CANONICAL_AAS
        }

    def _masked_log_probs(self, sequence: str, positions_1based: Sequence[int]) -> Dict[int, Dict[str, float]]:
        """Compute 20-AA log-probabilities when masking each requested position individually."""
        seq = sequence.strip().upper()
        uniq_positions = sorted(set(int(p) for p in positions_1based))
        if not uniq_positions:
            return {}
        if self._provider is not None:
            return self._provider(seq, uniq_positions)

        self._ensure_loaded()
        import torch

        encoded = self._tokenizer(seq, return_tensors="pt", add_special_tokens=True)
        base_ids = encoded["input_ids"][0]
        # Verify 1-to-1 residue alignment: token 0 is <cls>, residue pos (1-based) is token index pos
        if int(base_ids.shape[0]) != len(seq) + 2:
            raise ValueError(f"ESM2 tokenization length mismatch: got {int(base_ids.shape[0])} for {len(seq)} aa")

        mask_id = int(self._tokenizer.mask_token_id)
        results: Dict[int, Dict[str, float]] = {}

        for start in range(0, len(uniq_positions), self.batch_size):
            chunk = uniq_positions[start : start + self.batch_size]
            batch = base_ids.unsqueeze(0).repeat(len(chunk), 1)
            for row_i, pos in enumerate(chunk):
                batch[row_i, pos] = mask_id
            batch = batch.to(self._device)
            with torch.inference_mode():
                logits = self._model(input_ids=batch).logits
                for row_i, pos in enumerate(chunk):
                    log_probs = torch.log_softmax(logits[row_i, pos].float(), dim=-1)
                    results[pos] = {
                        aa: float(log_probs[tid].item())
                        for aa, tid in self._aa_token_ids.items()
                    }
        return results

    def _joint_masked_log_probs(self, sequence: str, positions_1based: Sequence[int]) -> Dict[int, Dict[str, float]]:
        """Mask all given positions simultaneously (for multi-point mutations)."""
        seq = sequence.strip().upper()
        uniq_positions = sorted(set(int(p) for p in positions_1based))
        if len(uniq_positions) <= 1 or self._provider is not None:
            return self._masked_log_probs(seq, uniq_positions)

        self._ensure_loaded()
        import torch

        encoded = self._tokenizer(seq, return_tensors="pt", add_special_tokens=True)
        ids = encoded["input_ids"].clone()
        mask_id = int(self._tokenizer.mask_token_id)
        for pos in uniq_positions:
            ids[0, pos] = mask_id
        ids = ids.to(self._device)

        with torch.inference_mode():
            logits = self._model(input_ids=ids).logits[0]
            out: Dict[int, Dict[str, float]] = {}
            for pos in uniq_positions:
                log_probs = torch.log_softmax(logits[pos].float(), dim=-1)
                out[pos] = {
                    aa: float(log_probs[tid].item())
                    for aa, tid in self._aa_token_ids.items()
                }
        return out

    def profile_sites(self, sequence: str, positions_1based: Iterable[int]) -> Dict[int, SiteProfile]:
        """Compute full 20-AA Masked Marginal LLR profiles for requested positions."""
        seq = sequence.strip().upper()
        analysis = analyze_chain_v3(seq)
        pos_list = sorted(set(int(p) for p in positions_1based if 1 <= int(p) <= len(seq)))
        lp_map = self._masked_log_probs(seq, pos_list)

        profiles: Dict[int, SiteProfile] = {}
        for pos in pos_list:
            wt = seq[pos - 1]
            lps = lp_map[pos]
            wt_lp = lps[wt]
            llrs = {aa: round(lps[aa] - wt_lp, 4) for aa in CANONICAL_AAS}
            ranked = sorted(CANONICAL_AAS, key=lambda a: lps[a], reverse=True)
            wt_rank = ranked.index(wt) + 1
            profiles[pos] = SiteProfile(
                position=pos,
                wt=wt,
                region=analysis.segmentation.region_at(pos),
                wt_log_prob=round(wt_lp, 4),
                wt_prob=round(math.exp(wt_lp), 4),
                wt_rank=wt_rank,
                entropy_bits=_shannon_entropy_bits(lps),
                llrs=llrs,
            )
        return profiles

    def score_mutation(self, sequence: str, mutation_spec: str) -> MutationScore:
        """Score a single- or multi-point mutation using ESM2 Masked Marginal LLR."""
        seq = sequence.strip().upper()
        muts = parse_mutations(mutation_spec, seq)
        mutant_seq = apply_mutations(seq, muts)

        positions = [m.position for m in muts]
        lp_map = self._joint_masked_log_probs(seq, positions)
        per_site: Dict[str, float] = {}
        total_llr = 0.0
        for m in muts:
            val = lp_map[m.position][m.mut] - lp_map[m.position][m.wt]
            per_site[m.label] = round(val, 4)
            total_llr += val

        # Deterministic biophysical shift on this chain
        wt_q = net_charge(seq, 7.4, disulfide_cys=2)
        mut_q = net_charge(mutant_seq, 7.4, disulfide_cys=2)
        wt_pi = isoelectric_point(seq, disulfide_cys=2)
        mut_pi = isoelectric_point(mutant_seq, disulfide_cys=2)
        wt_grv = gravy(seq)
        mut_grv = gravy(mutant_seq)

        return MutationScore(
            mutations=tuple(m.label for m in muts),
            mutant_sequence=mutant_seq,
            total_llr=round(total_llr, 4),
            per_site_llr=per_site,
            tolerance_tier=classify_llr(total_llr),
            delta_net_charge_ph74=round(mut_q - wt_q, 3),
            delta_pi=round(mut_pi - wt_pi, 3),
            delta_gravy=round(mut_grv - wt_grv, 4),
        )

    def scan_liability_derisking(
        self,
        sequence: str,
        target: LiabilityHit,
        *,
        top_k: int = 10,
    ) -> List[DeRiskingCandidate]:
        """Evaluate all 19 single-point substitutions at every residue of a liability motif.

        Checks both ESM2 evolutionary tolerance (LLR) AND whether the mutation
        cleanly resolves the target liability without creating a new high/medium
        liability (e.g. N55D turning NG deamidation into DG isomerization).
        """
        seq = sequence.strip().upper()
        base_analysis = analyze_chain_v3(seq, chain_label=target.chain)
        base_keys = {(h.category, h.motif, h.start, h.end) for h in base_analysis.liabilities}
        target_key = (target.category, target.motif, target.start, target.end)
        wt_q = net_charge(seq, 7.4, disulfide_cys=2)
        wt_grv = gravy(seq)

        span_positions = list(range(target.start, target.end + 1))
        profiles = self.profile_sites(seq, span_positions)

        candidates: List[DeRiskingCandidate] = []
        for pos in span_positions:
            prof = profiles[pos]
            wt = prof.wt
            for aa in CANONICAL_AAS:
                if aa == wt:
                    continue
                mut_seq = seq[: pos - 1] + aa + seq[pos:]
                mut_analysis = analyze_chain_v3(mut_seq, chain_label=target.chain)
                mut_keys = {(h.category, h.motif, h.start, h.end) for h in mut_analysis.liabilities}

                target_resolved = target_key not in mut_keys
                added = [
                    h
                    for h in mut_analysis.liabilities
                    if (h.category, h.motif, h.start, h.end) not in base_keys
                    and h.severity in ("high", "medium")
                ]
                new_labels = tuple(f"{h.category}:{h.motif}@{h.start}({h.region})" for h in added)
                clean = target_resolved and len(added) == 0

                llr = prof.llrs[aa]
                mut_q = net_charge(mut_seq, 7.4, disulfide_cys=2)
                mut_grv = gravy(mut_seq)

                candidates.append(
                    DeRiskingCandidate(
                        mutation=f"{wt}{pos}{aa}",
                        position=pos,
                        wt=wt,
                        mut=aa,
                        region=prof.region,
                        llr=llr,
                        tolerance_tier=classify_llr(llr),
                        site_entropy_bits=prof.entropy_bits,
                        target_resolved=target_resolved,
                        new_liabilities=new_labels,
                        clean_derisk=clean,
                        delta_net_charge_ph74=round(mut_q - wt_q, 3),
                        delta_gravy=round(mut_grv - wt_grv, 4),
                        mutant_sequence=mut_seq,
                    )
                )

        # Rank: clean de-risking first, then resolved-with-side-effect, then highest ESM2 LLR
        candidates.sort(key=lambda c: (c.clean_derisk, c.target_resolved, c.llr), reverse=True)
        return candidates[:top_k] if top_k > 0 else candidates
