"""Audit dữ liệu kiểm thử ngoài trước khi commit.

Mục đích:
- kiểm tra manifest/giấy phép/checksum của từng nguồn;
- phát hiện PII trong text nguồn (mask trước khi in);
- phát hiện rò rỉ doc/câu hỏi giữa dev và acceptance;
- kiểm tra dữ liệu ngoài/generated không bị Git track.

Đây là audit hỗ trợ quyết định, không thay thế đánh giá pháp lý hoặc DLP đầy đủ.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import unicodedata
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import external_corpus as corpus

PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("phone", re.compile(r"(?<!\d)(?:\+84|0)(?:[ .-]?\d){9,10}(?!\d)")),
    ("email", re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")),
    ("cccd", re.compile(r"(?i)(?:cccd|cmnd|căn cước|can cuoc|hộ chiếu|ho chieu)[^\d\n]{0,24}(\d{9}|\d{12})")),
    ("tax", re.compile(r"(?i)(?:mst|mã số thuế|ma so thue)[^\d\n]{0,24}(\d{10}|\d{13})")),
    ("bank", re.compile(r"(?i)(?:stk|số tài khoản|so tai khoan|tài khoản ngân hàng)[^\d\n]{0,30}(\d{6,20})")),
)
PII_LABELS = {
    "phone": "số điện thoại",
    "email": "email",
    "cccd": "CCCD/CMND/hộ chiếu",
    "tax": "mã số thuế",
    "bank": "số tài khoản",
}
SECRET_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{20,}"),
)
MAX_SAMPLES = 40
MAX_FILE_BYTES = 80 * 1024 * 1024


def _mask(value: str) -> str:
    value = value.strip()
    if "@" in value:
        local, _, domain = value.partition("@")
        return f"{local[:2]}***@{domain}"
    digits = re.sub(r"\D", "", value)
    if len(digits) >= 8:
        return f"{digits[:4]}***{digits[-4:]}"
    return value[:2] + "***" + value[-2:] if len(value) > 4 else "***"


def find_pii(text: str) -> list[dict[str, str]]:
    """Trả về các PII phát hiện, value đã mask; không trả raw số/email."""
    findings: list[dict[str, str]] = []
    for kind, pattern in PII_PATTERNS:
        for match in pattern.finditer(text):
            raw = match.group(1) if match.lastindex else match.group(0)
            findings.append({"type": kind, "label": PII_LABELS[kind], "value": _mask(raw)})
    return findings


def redact_pii(text: str) -> str:
    """Che PII/secret trước khi gửi ngữ cảnh ra provider bên ngoài."""
    redacted = text
    for kind, pattern in PII_PATTERNS:
        redacted = pattern.sub(f"[REDACTED:{kind}]", redacted)
    for pattern in SECRET_PATTERNS:
        redacted = pattern.sub("[REDACTED:secret]", redacted)
    return redacted


def _norm_question(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).lower()
    value = re.sub(r"[^\w\s]", " ", value, flags=re.UNICODE)
    return re.sub(r"\s+", " ", value).strip()


def _tokens(value: str) -> set[str]:
    return {t for t in _norm_question(value).split() if len(t) > 1}


def find_gold_leakage(dev: list[dict[str, Any]], acceptance: list[dict[str, Any]]) -> dict[str, Any]:
    """Tìm doc overlap, câu hỏi trùng/na ná giữa hai split."""
    dev_docs = {str(e.get("doc_id")) for c in dev for e in (c.get("evidence") or []) if e.get("doc_id")}
    acc_docs = {str(e.get("doc_id")) for c in acceptance for e in (c.get("evidence") or []) if e.get("doc_id")}
    doc_overlap = sorted(dev_docs & acc_docs)

    exact: list[dict[str, str]] = []
    near: list[dict[str, Any]] = []
    acc_by_norm: dict[str, dict[str, Any]] = {}
    for c in acceptance:
        acc_by_norm.setdefault(_norm_question(str(c.get("question") or "")), c)
    for c in dev:
        key = _norm_question(str(c.get("question") or ""))
        if key and key in acc_by_norm:
            exact.append({"dev_id": str(c.get("id")), "acc_id": str(acc_by_norm[key].get("id"))})

    # Near-duplicate đủ lớn mới đáng báo; tránh cặp câu ngắn trùng vài token.
    for d in dev:
        dt = _tokens(str(d.get("question") or ""))
        if len(dt) < 4:
            continue
        for a in acceptance:
            at = _tokens(str(a.get("question") or ""))
            if len(at) < 4:
                continue
            union = dt | at
            if not union:
                continue
            score = len(dt & at) / len(union)
            if score >= 0.9 and _norm_question(str(d.get("question") or "")) != _norm_question(str(a.get("question") or "")):
                near.append({
                    "dev_id": str(d.get("id")),
                    "acc_id": str(a.get("id")),
                    "similarity": round(score, 3),
                })
    return {"doc_overlap": doc_overlap, "question_exact": exact, "near_duplicates": near[:20]}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def audit_manifest(root: Path) -> list[str]:
    """Kiểm tra manifest, license và checksum; trả danh sách lỗi."""
    manifest_path = root / "manifest.generated.json"
    if not manifest_path.exists():
        return [f"thiếu manifest: {manifest_path}"]
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"manifest lỗi: {exc}"]

    policies = {p.key: p for p in corpus.SOURCE_POLICIES}
    errors: list[str] = []
    sources = manifest.get("sources")
    if not isinstance(sources, dict) or not sources:
        return ["manifest không có sources"]

    for key, source in sources.items():
        policy = policies.get(key)
        if policy is None:
            errors.append(f"nguồn lạ trong manifest: {key}")
            continue
        if policy.status != "approved" or not policy.commercial_ok or policy.gated:
            errors.append(f"{key}: nguồn không được phép tải/commit")
        if not source.get("license"):
            errors.append(f"{key}: thiếu license")
        elif str(source["license"]) != policy.license:
            errors.append(f"{key}: license {source['license']} != policy {policy.license}")
        if source.get("status") != policy.status:
            errors.append(f"{key}: status {source.get('status')} != policy {policy.status}")
        if bool(source.get("commercial_ok")) != policy.commercial_ok:
            errors.append(f"{key}: commercial_ok không khớp policy")

        files = source.get("files") or {}
        if not isinstance(files, dict) or not files:
            errors.append(f"{key}: manifest không có files")
            continue
        for rel, meta in files.items():
            path = Path(meta.get("path") or (root / source.get("dir", "") / rel))
            if not path.exists():
                errors.append(f"{key}: thiếu file {rel}")
                continue
            if int(meta.get("size", -1)) != path.stat().st_size:
                errors.append(f"{key}: size sai {rel}")
            expected = str(meta.get("sha256") or "")
            if not expected or _sha256(path) != expected:
                errors.append(f"{key}: sha256 sai {rel}")

    # Không được có thư mục nguồn chưa khai báo trong root.
    known_dirs = {str(s.get("dir") or "") for s in sources.values()}
    for child in root.iterdir():
        if child.is_dir() and child.name not in known_dirs and child.name != ".cache":
            errors.append(f"thư mục nguồn chưa khai báo: {child.name}")
    return errors


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def _iter_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    with path.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.strip():
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(item, dict):
                    yield item


def _source_texts(root: Path) -> Iterator[tuple[str, str]]:
    base = root / "vn-enterprise-rag-bench300"
    qpath = base / "questions" / "questions.jsonl"
    if qpath.exists():
        for item in _iter_jsonl(qpath):
            yield "bench300:questions", " ".join(str(item.get(k) or "") for k in ("question", "answer", "notes"))
    ppath = base / "pages.jsonl"
    if ppath.exists():
        for item in _iter_jsonl(ppath):
            yield "bench300:pages", str(item.get("text") or "")

    for sub in ("real", "receipt", "contract"):
        meta = root / "nrl-ocr" / sub / "metadata.jsonl"
        if meta.exists():
            for item in _iter_jsonl(meta):
                yield f"nrl:{sub}", " ".join(str(v) for v in _strings(item))

    for path in (root / "empathai").glob("*.jsonl") if (root / "empathai").exists() else []:
        for item in _iter_jsonl(path):
            yield f"empath:{path.name}", " ".join(_strings(item))

    chat = root / "5cd-ecommerce" / "ecommerce_multiturn.json"
    if chat.exists() and chat.stat().st_size <= MAX_FILE_BYTES:
        try:
            data = json.loads(chat.read_text(encoding="utf-8", errors="replace"))
        except json.JSONDecodeError:
            data = []
        for item in data if isinstance(data, list) else []:
            yield "5cd:conversations", " ".join(_strings(item))


def audit_pii(root: Path) -> dict[str, Any]:
    counts: dict[str, int] = {}
    samples: list[dict[str, str]] = []
    secrets: list[str] = []
    for source, text in _source_texts(root):
        for finding in find_pii(text):
            counts[finding["type"]] = counts.get(finding["type"], 0) + 1
            if len(samples) < MAX_SAMPLES:
                samples.append({"source": source, **finding})
        for pattern in SECRET_PATTERNS:
            if pattern.search(text):
                if len(secrets) < 10:
                    secrets.append(source)
                break
    total = sum(counts.values())
    return {
        "status": "review" if total or secrets else "pass",
        "total": total,
        "counts": counts,
        "samples": samples,
        "secret_sources": sorted(set(secrets)),
    }


def audit_repo_hygiene(repo: Path) -> dict[str, Any]:
    """Dữ liệu ngoài/generated không được tracked; kiểm tra .gitignore."""
    errors: list[str] = []
    tracked: list[str] = []
    target = repo / "testdata"
    if target.exists():
        try:
            out = subprocess.run(
                ["git", "-C", str(repo), "ls-files", "--", "testdata/external", "testdata/generated"],
                check=False, capture_output=True, text=True,
            )
            tracked = [line for line in out.stdout.splitlines() if line.strip()]
        except OSError as exc:
            errors.append(f"không chạy được git: {exc}")
    if tracked:
        errors.append(f"có {len(tracked)} file dữ liệu bị Git track trong testdata")
    for rel in ("testdata/external", "testdata/generated"):
        path = repo / rel
        if path.exists():
            try:
                out = subprocess.run(
                    ["git", "-C", str(repo), "check-ignore", "-q", rel],
                    check=False,
                )
                if out.returncode != 0:
                    errors.append(f"{rel} chưa được .gitignore")
            except OSError as exc:
                errors.append(f"không chạy được git check-ignore: {exc}")
    return {"ok": not errors, "tracked": tracked[:20], "errors": errors}


def audit_external_root(root: Path, repo: Path | None = None) -> dict[str, Any]:
    errors = audit_manifest(root)
    license_ok = not errors
    pii = audit_pii(root) if license_ok else {"status": "skipped", "total": 0, "counts": {}, "samples": [], "secret_sources": []}
    leakage: dict[str, Any] = {"doc_overlap": [], "question_exact": [], "near_duplicates": []}
    if license_ok and (root / "vn-enterprise-rag-bench300" / "questions" / "questions.jsonl").exists():
        try:
            dev = corpus.load_bench300(root, "dev")
            acceptance = corpus.load_bench300(root, "acceptance")
            leakage = find_gold_leakage(dev, acceptance)
        except (OSError, ValueError, KeyError) as exc:
            errors.append(f"không đọc được split: {exc}")
            license_ok = False
    hygiene = audit_repo_hygiene(repo or Path.cwd()) if repo is not None else {"ok": True, "tracked": [], "errors": []}

    fail = bool(errors or leakage["doc_overlap"] or leakage["question_exact"] or hygiene["errors"])
    review = pii["status"] == "review" or bool(leakage["near_duplicates"])
    status = "fail" if fail else ("review" if review else "pass")
    return {
        "audited_at": datetime.now(timezone.utc).isoformat(),
        "root": str(root),
        "status": status,
        "license": {"ok": license_ok, "errors": errors},
        "pii": pii,
        "gold_leakage": leakage,
        "repo_hygiene": hygiene,
    }


def write_markdown(report: dict[str, Any], path: Path) -> None:
    lines = [
        "# Audit dữ liệu kiểm thử ngoài",
        "",
        f"- Thời điểm: `{report['audited_at']}`",
        f"- Root: `{report['root']}`",
        f"- Trạng thái: **{report['status'].upper()}**",
        "",
        "## License/checksum",
        "",
        f"- OK: `{report['license']['ok']}`",
    ]
    for err in report["license"]["errors"][:50]:
        lines.append(f"- Lỗi: {err}")
    lines += ["", "## PII", "", f"- Tổng: **{report['pii']['total']}**", f"- Theo loại: `{report['pii']['counts']}`"]
    for s in report["pii"]["samples"][:20]:
        lines.append(f"- `{s['source']}` — {s['label']}: `{s['value']}`")
    if report["pii"].get("secret_sources"):
        lines.append(f"- Nguồn có mẫu giống secret: `{report['pii']['secret_sources']}`")
    lines += ["", "## Gold leakage", ""]
    lines.append(f"- Doc overlap: `{report['gold_leakage']['doc_overlap']}`")
    lines.append(f"- Câu trùng: `{len(report['gold_leakage']['question_exact'])}`")
    lines.append(f"- Câu gần trùng: `{len(report['gold_leakage']['near_duplicates'])}`")
    lines += ["", "## Git hygiene", ""]
    lines.append(f"- OK: `{report['repo_hygiene']['ok']}`")
    for err in report["repo_hygiene"]["errors"]:
        lines.append(f"- Lỗi: {err}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit external corpus trước khi commit")
    parser.add_argument("--root", type=Path, default=Path("F:/duyai-ai-testdata/external"))
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--json-out", type=Path)
    parser.add_argument("--md-out", type=Path)
    args = parser.parse_args()
    report = audit_external_root(args.root, args.repo)
    if args.json_out:
        args.json_out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.md_out:
        write_markdown(report, args.md_out)
    print(json.dumps({k: report[k] for k in ("status", "license", "gold_leakage", "repo_hygiene")}, ensure_ascii=False, indent=2))
    print(f"PII total={report['pii']['total']} counts={report['pii']['counts']}")
    if report["status"] == "fail":
        print("AUDIT_FAIL", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
