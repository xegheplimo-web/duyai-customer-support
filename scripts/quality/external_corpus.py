"""Kho dữ liệu kiểm thử tiếng Việt bên ngoài, có kiểm soát giấy phép.

Nguyên tắc:
- Chỉ tải các nguồn đã đánh dấu ``approved`` và cho phép dùng thương mại.
- Dữ liệu gốc nằm ngoài repo; module này chỉ tạo manifest/case chuẩn hoá.
- Mỗi split (dev/acceptance) dùng tenant và kho kiến thức riêng.
- Không tự sinh câu hỏi/đáp án khi nguồn bên ngoài đã có bản ghi gốc.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

BENCH300_SOURCE = "daudaudinang/vn-enterprise-rag-bench300"
BENCH300_LICENSE = "CC-BY-SA-4.0"
BENCH300_DEV_DOCS = ("L01", "L02", "L05", "L06", "L114")
BENCH300_ACCEPTANCE_DOCS = ("L03", "L10", "L100", "L105", "L110")
BENCH300_SPLIT_DOCS = {
    "dev": frozenset(BENCH300_DEV_DOCS),
    "acceptance": frozenset(BENCH300_ACCEPTANCE_DOCS),
}

BENCH300_SCENARIOS = {
    "single": "tra_cuu_mot_tai_lieu",
    "needle": "chi_tiet_nam_sau",
    "synthesis": "tong_hop_nhieu_doan",
    "multi_hop": "tong_hop_nhieu_tai_lieu",
    "false_premise": "bat_gia_dinh_sai",
    "unanswerable": "khong_co_du_lieu",
    "version": "phan_biet_phien_ban",
    "prior_trap": "quy_dinh_noi_bo",
}


@dataclass(frozen=True)
class SourcePolicy:
    key: str
    name: str
    url: str
    license: str
    commercial_ok: bool
    status: str                 # approved | excluded | deferred | reference
    gated: bool = False
    redistribution: str = ""
    reason: str = ""

    @property
    def approved(self) -> bool:
        return self.status == "approved"


SOURCE_POLICIES: tuple[SourcePolicy, ...] = (
    SourcePolicy(
        key="bench300",
        name="VN Enterprise RAG Bench 300",
        url="https://huggingface.co/datasets/daudaudinang/vn-enterprise-rag-bench300",
        license=BENCH300_LICENSE,
        commercial_ok=True,
        status="approved",
        redistribution="Ghi nguồn và chia sẻ lại theo CC BY-SA 4.0; không commit toàn bộ dữ liệu vào repo.",
        reason="300 tài liệu doanh nghiệp đa định dạng, 4.561 câu hỏi có đáp án và vị trí bằng chứng; phù hợp nhất cho RAG.",
    ),
    SourcePolicy(
        key="5cd",
        name="Vietnamese Ecommerce Multi-turn Chat",
        url="https://huggingface.co/datasets/5CD-AI/Vietnamese-Ecommerce-Multi-turn-Chat",
        license="Apache-2.0",
        commercial_ok=True,
        status="approved",
        redistribution="Giữ thông báo giấy phép Apache-2.0; không commit toàn bộ dữ liệu.",
        reason="1.482 hội thoại thương mại điện tử nhiều lượt, tiếng Việt tự nhiên; dùng cho smoke hội thoại, không dùng làm đáp án sự thật.",
    ),
    SourcePolicy(
        key="empath",
        name="EmpathAI DPO/SFT Vietnamese E-commerce CSKH",
        url="https://huggingface.co/datasets/thanhhoangnvbg/empathAI-dpo-vi",
        license="MIT",
        commercial_ok=True,
        status="approved",
        redistribution="Giữ thông báo giấy phép MIT; không commit toàn bộ dữ liệu.",
        reason="Có cặp chosen/rejected về khiếu nại, hoàn tiền, từ chối bịa trạng thái đơn; dùng để kiểm tra an toàn và handoff.",
    ),
    SourcePolicy(
        key="nrl_ocr",
        name="Vietnamese scanned document evaluation set",
        url="https://huggingface.co/datasets/nrl-ai/vn-ocr-documents-eval",
        license="CC0-1.0 / Public Domain",
        commercial_ok=True,
        status="approved",
        redistribution="Chỉ dùng các config real/receipt/contract đã xác định CC0 hoặc Public Domain; không commit ảnh.",
        reason="Ảnh scan thật và hoá đơn/hợp đồng tổng hợp có ground-truth text; dùng kiểm tra OCR, không dùng cho câu trả lời khách.",
    ),
    SourcePolicy(
        key="csconda",
        name="CSConDa Vietnamese Customer Support QA",
        url="https://huggingface.co/datasets/ura-hcmut/Vietnamese-Customer-Support-QA",
        license="CC-BY-NC-4.0",
        commercial_ok=False,
        status="excluded",
        gated=True,
        reason="Non-commercial, yêu cầu chấp thuận và không được dùng cho sản phẩm thương mại khi chưa có quyền.",
    ),
    SourcePolicy(
        key="viedococr",
        name="GreenNode VieDocOCR Benchmark",
        url="https://huggingface.co/datasets/GreenNode/VieDocOCR-Benchmark",
        license="other / mixed-per-subset",
        commercial_ok=False,
        status="excluded",
        gated=True,
        reason="Gated manual, giấy phép từng subset chưa xác định quyền thương mại; không tải/không dùng.",
    ),
    SourcePolicy(
        key="greenocr",
        name="GreenNode GreenOCR Dataset",
        url="https://huggingface.co/datasets/GreenNode/GreenOCR-Dataset",
        license="other",
        commercial_ok=False,
        status="excluded",
        gated=True,
        reason="Gated, giấy phép chưa đủ rõ; không tải/không dùng.",
    ),
    SourcePolicy(
        key="voer",
        name="Thư viện Học liệu mở Việt Nam (VOER)",
        url="https://voer.edu.vn/",
        license="per-document / chưa xác định",
        commercial_ok=False,
        status="excluded",
        reason="Giấy phép từng tài liệu không đồng nhất và chưa có phép tái sử dụng thương mại; chỉ là nguồn tham khảo.",
    ),
    SourcePolicy(
        key="sailor2",
        name="Vi's RAG (sailor2/Vietnamese_RAG)",
        url="https://huggingface.co/datasets/sailor2/Vietnamese_RAG",
        license="Apache-2.0",
        commercial_ok=True,
        status="deferred",
        reason="Giấy phép dataset Apache-2.0 nhưng nguồn gốc ZALO Legal QA/BKNewsCorpus và nhãn do model sinh chưa được xác minh; chưa dùng khi chưa có nhu cầu.",
    ),
)


def approved_sources() -> tuple[SourcePolicy, ...]:
    """Chỉ các nguồn đã qua kiểm tra giấy phép và quyền thương mại."""
    return tuple(s for s in SOURCE_POLICIES if s.approved and s.commercial_ok and not s.gated)


def validate_source_policies() -> list[str]:
    """Trả về lỗi cấu hình; dùng trong CI để không vô tình bật nguồn bị cấm."""
    errors: list[str] = []
    keys: set[str] = set()
    for s in SOURCE_POLICIES:
        if s.key in keys:
            errors.append(f"trùng khóa nguồn: {s.key}")
        keys.add(s.key)
        if s.approved and not s.commercial_ok:
            errors.append(f"{s.key}: approved nhưng không cho phép thương mại")
        if s.approved and s.gated:
            errors.append(f"{s.key}: approved nhưng vẫn gated")
        if s.approved and not s.url.startswith("https://"):
            errors.append(f"{s.key}: thiếu URL https")
        if s.approved and not s.license:
            errors.append(f"{s.key}: thiếu giấy phép")
    return errors


def _read_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    with path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def _short_answer(answer: Any, limit: int = 80) -> bool:
    value = str(answer or "").strip()
    return bool(value) and len(value) <= limit and "\n" not in value


def _format_for(manifest: dict[str, dict[str, Any]], doc_ids: Iterable[str]) -> str:
    formats = {str(manifest[d].get("format") or "").lower() for d in doc_ids if d in manifest}
    formats.discard("")
    if len(formats) == 1:
        return next(iter(formats))
    return "mixed" if formats else "unknown"


def _bench300_doc_ids(split: str) -> tuple[str, ...]:
    if split == "dev":
        return BENCH300_DEV_DOCS
    if split == "acceptance":
        return BENCH300_ACCEPTANCE_DOCS
    raise ValueError("split phải là 'dev' hoặc 'acceptance'")


def load_bench300(root: Path, split: str) -> list[dict[str, Any]]:
    """Chuẩn hoá câu hỏi Bench300 thành case của test harness hiện có.

    Dev và acceptance dùng hai tập tài liệu rời nhau. Câu hỏi chỉ được nhận
    nếu toàn bộ bằng chứng nằm trong tập tài liệu của split đó.
    """
    base = Path(root) / "vn-enterprise-rag-bench300"
    manifest = {str(x["doc_id"]): x for x in _read_jsonl(base / "manifest.jsonl")}
    allowed_docs = set(_bench300_doc_ids(split))
    cases: list[dict[str, Any]] = []
    for q in _read_jsonl(base / "questions" / "questions.jsonl"):
        evidence = [e for e in (q.get("evidence") or []) if e.get("doc_id")]
        if not evidence or any(e["doc_id"] not in allowed_docs for e in evidence):
            continue
        doc_ids = sorted({str(e["doc_id"]) for e in evidence})
        evidence_all = [{"doc_id": str(e["doc_id"]), "page": int(e["page"]) if e.get("page") is not None else None} for e in evidence]
        answer = str(q.get("answer") or "").strip()
        cases.append({
            "id": f"bench300:{q['qid']}",
            "group": "external/bench300",
            "kind": "external",
            "tenant": f"bench300-{split}",
            "split": split,
            "message": str(q["question"]),
            "question": str(q["question"]),
            "reference_answer": answer,
            "answerable": bool(q.get("answerable", True)),
            "expect_any": [answer] if q.get("answerable", True) and _short_answer(answer) else [],
            "expect_language": "vi",
            "expect_source_ids": doc_ids,
            "expect_pages": [{"doc_id": e["doc_id"], "page": e["page"]} for e in evidence_all if e["page"] is not None],
            "evidence": evidence_all,
            "acceptable_docs": list(q.get("acceptable_docs") or []),
            "hard_negatives": list(q.get("hard_negatives") or []),
            "domain": "doanh_nghiep",
            "format": _format_for(manifest, doc_ids),
            "difficulty": str((q.get("lex") or {}).get("bucket") or "medium"),
            "scenario": BENCH300_SCENARIOS.get(str(q.get("category") or ""), "tra_cuu_kien_thuc"),
            "form": str(q.get("form") or ""),
            "retrieval_type": str(q.get("retrieval_type") or ""),
            "source": BENCH300_SOURCE,
            "source_url": "https://huggingface.co/datasets/" + BENCH300_SOURCE,
            "license": BENCH300_LICENSE,
            "source_file": "questions/questions.jsonl",
            "qid": str(q["qid"]),
        })
    # Không để một câu hỏi bị nhận hai lần nếu nguồn có dòng trùng.
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for c in cases:
        if c["id"] not in seen:
            seen.add(c["id"])
            unique.append(c)
    return unique


def build_bench300_kb(root: Path, split: str) -> list[dict[str, Any]]:
    """Tạo tài liệu KB đầy đủ cho 10 tài liệu của split.

    Giữ **toàn bộ trang** của tài liệu (không chỉ trang chứa bằng chứng) và đánh
    dấu ``[[Lxx page N]]`` để harness kiểm tra retrieval cấp tài liệu/trang.
    Không đưa 300 tài liệu vào một tenant; dev/acceptance là hai kho riêng.
    """
    if split not in BENCH300_SPLIT_DOCS:
        raise ValueError(f"split lạ: {split}")
    base = Path(root) / "vn-enterprise-rag-bench300"
    manifest = {str(x["doc_id"]): x for x in _read_jsonl(base / "manifest.jsonl")}
    selected = BENCH300_SPLIT_DOCS[split]
    pages: dict[str, list[tuple[int, str]]] = {}
    with (base / "pages.jsonl").open(encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            row = json.loads(line)
            doc_id = str(row.get("doc_id"))
            if doc_id not in selected:
                continue
            text = str(row.get("text") or "")
            if text.strip():
                pages.setdefault(doc_id, []).append((int(row.get("page") or 0), text))
    out: list[dict[str, Any]] = []
    for doc_id in sorted(selected):
        blocks = [f"[[{doc_id} page {p}]]\n{text}" for p, text in sorted(pages.get(doc_id) or [])]
        if not blocks:
            raise ValueError(f"Không có trang cho {doc_id}")
        meta = manifest.get(doc_id, {})
        out.append({
            "tenant": f"bench300-{split}",
            "split": split,
            "doc_id": doc_id,
            "title": f"{doc_id} — {meta.get('file_name') or doc_id}",
            "format": str(meta.get("format") or ""),
            "content": "\n\n".join(blocks),
            "source": BENCH300_SOURCE,
            "license": BENCH300_LICENSE,
        })
    return sorted(out, key=lambda x: x["doc_id"])


def _stable_split(value: str) -> str:
    bucket = int(hashlib.sha256(value.encode("utf-8")).hexdigest()[:8], 16) % 100
    return "dev" if bucket < 70 else "acceptance"


def load_empathai(root: Path, split: str) -> list[dict[str, Any]]:
    """Chuẩn hoá SFT/DPO; giữ nguyên câu hỏi, câu trả lời chuẩn và rejected."""
    if split not in {"dev", "acceptance"}:
        raise ValueError("split phải là 'dev' hoặc 'acceptance'")
    base = Path(root) / "empathai"
    suffix = "dev" if split == "dev" else "test"
    cases: list[dict[str, Any]] = []
    for kind in ("sft", "dpo"):
        path = base / f"{kind}_{suffix}.jsonl"
        for idx, row in enumerate(_read_jsonl(path)):
            if kind == "sft":
                messages = row.get("messages") or []
                user = next((m.get("content") for m in messages if m.get("role") == "user"), "")
                chosen = next((m.get("content") for m in messages if m.get("role") == "assistant"), "")
                system = next((m.get("content") for m in messages if m.get("role") == "system"), "")
                rejected = ""
            else:
                prompt = row.get("prompt") or []
                user = next((m.get("content") for m in reversed(prompt) if m.get("role") == "user"), "")
                chosen_messages = row.get("chosen") or []
                rejected_messages = row.get("rejected") or []
                chosen = chosen_messages[0].get("content", "") if chosen_messages else ""
                rejected = rejected_messages[0].get("content", "") if rejected_messages else ""
                system = next((m.get("content") for m in prompt if m.get("role") == "system"), "")
            if not str(user).strip() or not str(chosen).strip():
                continue
            text = str(user).casefold()
            scenario = "khieu_nai_hoan_tien" if any(k in text for k in ("hoàn tiền", "trả hàng", "khiếu nại", "đền bù")) else "cham_soc_khach_hang"
            cases.append({
                "id": f"empath:{kind}:{split}:{idx}",
                "group": "external/empath",
                "kind": "external",
                "tenant": f"empath-{split}",
                "split": split,
                "message": str(user),
                "question": str(user),
                "reference_answer": str(chosen),
                "rejected_reference": str(rejected),
                "reference_system": str(system),
                "expect_language": "vi",
                "expect_reply_count": 1,
                "domain": "thuong_mai_dien_tu",
                "format": "text",
                "difficulty": "hard",
                "scenario": scenario,
                "source": "thanhhoangnvbg/empathAI-dpo-vi",
                "source_url": "https://huggingface.co/datasets/thanhhoangnvbg/empathAI-dpo-vi",
                "license": "MIT",
                "source_file": f"{kind}_{suffix}.jsonl",
            })
    return cases


def load_5cd(root: Path, split: str) -> list[dict[str, Any]]:
    """Chuẩn hoá hội thoại 5CD, giữ toàn bộ lượt và câu trả lời tham chiếu."""
    if split not in {"dev", "acceptance"}:
        raise ValueError("split phải là 'dev' hoặc 'acceptance'")
    rows = json.loads((Path(root) / "5cd-ecommerce" / "ecommerce_multiturn.json").read_text(encoding="utf-8"))
    out: list[dict[str, Any]] = []
    for item in rows:
        cid = str(item.get("id"))
        if _stable_split(cid) != split:
            continue
        conversations = item.get("conversations") or []
        turns: list[dict[str, str]] = []
        for i, msg in enumerate(conversations):
            if msg.get("from") != "human":
                continue
            reply = next((x.get("value") for x in conversations[i + 1:] if x.get("from") == "gpt"), "")
            turns.append({"message": str(msg.get("value") or ""), "reference_reply": str(reply or "")})
        turns = [t for t in turns if t["message"].strip()]
        if not turns:
            continue
        out.append({
            "id": f"5cd:{cid}",
            "group": "external/5cd",
            "kind": "external-conversation",
            "tenant": f"commerce-{split}",
            "split": split,
            "message": turns[0]["message"],
            "question": turns[0]["message"],
            "turns": turns,
            "reference_answer": turns[0]["reference_reply"],
            "expect_language": "vi",
            "domain": "thuong_mai_dien_tu",
            "format": "text",
            "difficulty": "medium",
            "scenario": "tu_van_san_pham",
            "source": "5CD-AI/Vietnamese-Ecommerce-Multi-turn-Chat",
            "source_url": "https://huggingface.co/datasets/5CD-AI/Vietnamese-Ecommerce-Multi-turn-Chat",
            "license": "Apache-2.0",
            "source_file": "ecommerce_multiturn.json",
        })
    return out


def _normalise_ocr_license(value: str) -> tuple[str, bool]:
    low = value.casefold()
    if "public domain" in low:
        return "Public Domain", True
    if "cc0" in low:
        return "CC0-1.0", True
    return value, False


def load_ocr_documents(root: Path) -> list[dict[str, Any]]:
    """Trả về tài liệu scan gốc + ground-truth; không chuyển thành câu hỏi tự sinh."""
    base = Path(root) / "nrl-ocr"
    out: list[dict[str, Any]] = []
    for config in ("real", "receipt", "contract"):
        meta_path = base / config / "metadata.jsonl"
        if not meta_path.exists():
            continue
        for row in _read_jsonl(meta_path):
            file_name = str(row.get("file_name") or "")
            file_path = base / config / file_name
            if not file_path.exists():
                continue
            license_name, commercial = _normalise_ocr_license(str(row.get("license") or "CC0-1.0"))
            out.append({
                "tenant": "ocr-scans",
                "doc_id": str(row.get("doc_id") or file_name),
                "config": config,
                "title": str(row.get("title") or file_name),
                "file": str(file_path),
                "format": "image",
                "reference_text": str(row.get("text") or ""),
                "source_url": row.get("source_url"),
                "license": license_name,
                "commercial_ok": commercial,
                "source": "nrl-ai/vn-ocr-documents-eval",
            })
    return out


def source_by_key(key: str) -> SourcePolicy:
    for source in SOURCE_POLICIES:
        if source.key == key:
            return source
    raise KeyError(key)


def assert_case_licenses(cases: Iterable[dict[str, Any]]) -> None:
    """Chặn case từ nguồn bị cấm hoặc không rõ quyền thương mại."""
    approved = {s.key for s in approved_sources()}
    aliases = {
        BENCH300_SOURCE: "bench300",
        "5CD-AI/Vietnamese-Ecommerce-Multi-turn-Chat": "5cd",
        "thanhhoangnvbg/empathAI-dpo-vi": "empath",
        "nrl-ai/vn-ocr-documents-eval": "nrl_ocr",
    }
    for case in cases:
        source = str(case.get("source") or "")
        key = aliases.get(source)
        if key not in approved:
            raise ValueError(f"Nguồn chưa được duyệt thương mại: {source}")
        if case.get("license") in {"CC-BY-NC-4.0", "other", "other / mixed-per-subset"}:
            raise ValueError(f"Giấy phép bị chặn: {case.get('license')}")
