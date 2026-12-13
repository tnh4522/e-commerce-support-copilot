"""CLI for knowledge base upsert, delete, and status inspection."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .config import Settings
from .db import connect_db, ensure_seeded
from .kb import KnowledgeBase
from .models import DocumentInput


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage versioned knowledge base documents.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_upsert = subparsers.add_parser("upsert", help="Upsert one or more documents from JSON file.")
    p_upsert.add_argument("json_path", help="Path to JSON document or array of documents")
    p_upsert.add_argument("--data-dir", default=None, help="Runtime SQLite directory")

    p_delete = subparsers.add_parser("delete", help="Revoke all versions of a doc_id for a tenant.")
    p_delete.add_argument("doc_id", help="Document ID to revoke")
    p_delete.add_argument("--tenant", default="shop-a", help="Tenant ID (default: shop-a)")
    p_delete.add_argument("--data-dir", default=None, help="Runtime SQLite directory")

    p_info = subparsers.add_parser("info", help="Show current KB revision and active documents.")
    p_info.add_argument("--tenant", default="shop-a", help="Tenant ID (default: shop-a)")
    p_info.add_argument("--data-dir", default=None, help="Runtime SQLite directory")

    args = parser.parse_args(argv)
    settings = Settings.from_env(data_dir=args.data_dir)
    conn = connect_db(settings.db_path)
    try:
        ensure_seeded(conn, settings.corpus_path, settings.orders_path)
        kb = KnowledgeBase(conn)

        if args.command == "upsert":
            raw = json.loads(Path(args.json_path).read_text(encoding="utf-8"))
            items = raw if isinstance(raw, list) else [raw]
            docs = [DocumentInput.model_validate(item) for item in items]
            new_rev = kb.upsert_documents(docs)
            print(
                json.dumps(
                    {
                        "action": "upsert",
                        "count": len(docs),
                        "kb_revision": new_rev,
                        "docs": [{"tenant_id": d.tenant_id, "doc_id": d.doc_id, "version": d.version} for d in docs],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0

        if args.command == "delete":
            affected, new_rev = kb.delete_document(doc_id=args.doc_id, tenant_id=args.tenant)
            print(
                json.dumps(
                    {
                        "action": "delete",
                        "tenant_id": args.tenant,
                        "doc_id": args.doc_id,
                        "versions_revoked": affected,
                        "kb_revision": new_rev,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0

        if args.command == "info":
            active = kb.list_active_documents(
                tenant_id=args.tenant,
                business_date=settings.business_date,
            )
            print(
                json.dumps(
                    {
                        "tenant_id": args.tenant,
                        "business_date": settings.business_date,
                        "kb_revision": kb.get_revision(),
                        "active_documents": len(active),
                        "doc_ids": [f"{d.doc_id}@v{d.version}" for d in active],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0

        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
