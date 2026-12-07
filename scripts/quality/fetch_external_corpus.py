#!/usr/bin/env python3
"""Tải bộ dữ liệu kiểm thử tiếng Việt đã được duyệt giấy phép.

Dữ liệu nằm ngoài repo (mặc định ``F:/duyai-ai-testdata/external`` trên máy
Windows hoặc ``$DUYAI_EXTERNAL_DATA_DIR``). Không tải nguồn non-commercial,
gated hoặc chưa rõ quyền. Ghi manifest kèm sha256 để tái lập và kiểm tra.

Ví dụ:
  python scripts/quality/fetch_external_corpus.py --list
  python scripts/quality/fetch_external_corpus.py --source bench300 --source nrl_ocr
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from external_corpus import (
    SOURCE_POLICIES,
    approved_sources,
    validate_source_policies,
)

HF = "https://huggingface.co/datasets"
BENCH = f"{HF}/daudaudinang/vn-enterprise-rag-bench300/resolve/main"
BENCH_DOCS = (
    "L01_NovaERP_HuongDan_TaiChinh_KeToan_v4.2.pdf",
    "L02_NovaHRM_TaiLieu_NhanSu_TienLuong_v3.1.docx",
    "L03_HoSo_LuuTru_DuAn_DA-2025-02.pdf",
    "L05_NovaWiki_BanHang_CRM_XuatKhongGian.html",
    "L06_SoChiTiet_DoanhSo_CongNo_2024-2026.xlsx",
    "L10_SoTay_NhanVien_NovaViet_2025.docx",
    "L100_SOP-VH-07_SaoLuu_KhoiPhuc_v1.2.docx",
    "L105_NovaERP_HuongDan_TaiChinh_KeToan_v3.2.pdf",
    "L110_SoTay_BanLe_POS_Showroom_v1.0_BanIn_Scan.pdf",
    "L114_DaoTao_TienLuong_TrungDong_NovaHRM.pptx",
)
NRL = f"{HF}/nrl-ai/vn-ocr-documents-eval/resolve/main"
NRL_FILES = (
    "real/metadata.jsonl",
    *[f"real/{name}" for name in (
        "real_cv_3722_metro_p1.png", "real_hanoi_kh_173_festival_p1.png", "real_hanoi_qd_2280_water_p1.png",
        "real_hanoi_tb_453_flag_p1.png", "real_nq_115_ba_vi_p1.png", "real_qd_707_ttg_p1.png",
        "real_qd_729_ttg_p1.png", "real_tt_21_bct_fuel_p1.png", "real_tt_37_bca_vehicle_p1.png")],
    "receipt/metadata.jsonl",
    *[f"receipt/synth_receipt_00_{i:02d}_p1.png" for i in range(3)],
    "contract/metadata.jsonl",
    *[f"contract/synth_contract_00_{i:02d}_p1.png" for i in range(3)],
    "docs/real_qd_707_ttg.pdf",
    "docs/real_hanoi_tb_453_flag.pdf",
    "docs/receipt_hoa_don.pdf",
    "docs/contract_lao_dong.pdf",
)

PLAN: dict[str, tuple[str, tuple[str, ...]]] = {
    "bench300": (BENCH, ("manifest.jsonl", "facts.jsonl", "doc_cards.jsonl", "questions/questions.jsonl",
                         "questions/stats.md", "pages.jsonl", *[f"docs/{f}" for f in BENCH_DOCS])),
    "5cd": (f"{HF}/5CD-AI/Vietnamese-Ecommerce-Multi-turn-Chat/resolve/main", ("ecommerce_multiturn.json", "README.md")),
    "empath": (f"{HF}/thanhhoangnvbg/empathAI-dpo-vi/resolve/main",
               ("README.md", "sft_dev.jsonl", "sft_test.jsonl", "dpo_dev.jsonl", "dpo_test.jsonl")),
    "nrl_ocr": (NRL, NRL_FILES),
}
# Tên thư mục local ổn định, khớp với external_corpus.py và không phụ thuộc tên nguồn.
LOCAL_DIRS = {
    "bench300": "vn-enterprise-rag-bench300",
    "5cd": "5cd-ecommerce",
    "empath": "empathai",
    "nrl_ocr": "nrl-ocr",
}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _download(url: str, dest: Path, *, force: bool) -> dict[str, object]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0 and not force:
        return {"path": str(dest), "size": dest.stat().st_size, "sha256": _sha256(dest), "skipped": True}
    req = urllib.request.Request(url, headers={"User-Agent": "DuyAI-external-bench/1.0"})
    tmp = dest.with_suffix(dest.suffix + ".part")
    try:
        with urllib.request.urlopen(req, timeout=120) as response, tmp.open("wb") as out:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
        tmp.replace(dest)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
    return {"path": str(dest), "size": dest.stat().st_size, "sha256": _sha256(dest), "skipped": False}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=Path(os.environ.get("DUYAI_EXTERNAL_DATA_DIR", "F:/duyai-ai-testdata/external")))
    ap.add_argument("--source", action="append", choices=list(PLAN), help="nguồn cần tải; mặc định tất cả nguồn đã duyệt")
    ap.add_argument("--list", action="store_true", help="chỉ in kế hoạch, không tải")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    errors = validate_source_policies()
    if errors:
        print("LỖI CHÍNH SÁCH NGUỒN:", *errors, sep="\n  ")
        return 2
    wanted = args.source or [s.key for s in approved_sources() if s.key in PLAN]
    unknown = [x for x in wanted if x not in PLAN]
    if unknown:
        print(f"Nguồn chưa có kế hoạch tải: {unknown}")
        return 2

    if args.list:
        for key in wanted:
            policy = next(s for s in SOURCE_POLICIES if s.key == key)
            print(f"{key}: {policy.license} | commercial={policy.commercial_ok} | {len(PLAN[key][1])} files")
        return 0

    manifest: dict[str, Any] = {
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "root": str(args.root),
        "sources": {},
    }
    for key in wanted:
        policy = next(s for s in SOURCE_POLICIES if s.key == key)
        if not policy.approved or not policy.commercial_ok or policy.gated:
            print(f"TỪ CHỐI {key}: nguồn không đủ điều kiện thương mại/gated")
            return 2
        base_url, files = PLAN[key]
        source_entry = {"name": policy.name, "url": policy.url, "license": policy.license,
                        "commercial_ok": policy.commercial_ok, "redistribution": policy.redistribution,
                        "status": policy.status, "dir": LOCAL_DIRS[key], "files": {}}
        print(f"== {key}: {policy.name}")
        for rel in files:
            item = _download(f"{base_url}/{rel}", args.root / LOCAL_DIRS[key] / rel, force=args.force)
            source_entry["files"][rel] = item
            print(f"  {'skip' if item['skipped'] else 'ok  '} {rel} ({item['size']} bytes)")
        manifest["sources"][key] = source_entry

    out = args.root / "manifest.generated.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nManifest: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
