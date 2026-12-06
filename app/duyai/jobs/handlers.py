"""Đăng ký các loại việc chạy nền."""
from __future__ import annotations

from typing import Any

from .. import tenants
from ..ai import memory, pipeline
from ..knowledge import ingest
from .queue import handler


@handler("reply")
def _reply(job: dict[str, Any]) -> None:
    pipeline.process_conversation(job["tenant_id"], int(job["payload"]["conversation_id"]))


@handler("ingest_document")
def _ingest(job: dict[str, Any]) -> None:
    ingest.process_document(job["tenant_id"], int(job["payload"]["document_id"]))


@handler("memory_extract")
def _memory(job: dict[str, Any]) -> None:
    t = tenants.get(job["tenant_id"])
    if t:
        memory.extract_from_conversation(t, int(job["payload"]["contact_id"]), int(job["payload"]["conversation_id"]))


@handler("reconcile")
def _reconcile(job: dict[str, Any]) -> None:
    ingest.reconcile(job["tenant_id"])
