"""Admin endpoints for managing word books (词书).

Routes (all behind get_current_admin):
    GET    /api/admin/word-books                  - list all books
    POST   /api/admin/word-books                  - create
    PATCH  /api/admin/word-books/{book_id}        - update name/cover/sort/active
    DELETE /api/admin/word-books/{book_id}        - delete (cascades entries)
    GET    /api/admin/word-books/{book_id}/entries - list words
    POST   /api/admin/word-books/{book_id}/entries - batch add words
    POST   /api/admin/word-books/{book_id}/import-excel - .xlsx import
    DELETE /api/admin/word-books/{book_id}/entries/{entry_id} - delete one
    POST   /api/admin/word-books/{book_id}/preheat - SSE cache preheat
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import sqlite3
from typing import List

import openpyxl
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from database import get_db
from deps import get_current_admin
from models import (
    WordBookCreate,
    WordBookEntriesAdd,
    WordBookEntriesAddResult,
    WordBookEntryOut,
    WordBookOut,
    WordBookUpdate,
)
from services.llm import lookup_word
from services.tts import generate_tts_audio

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin/word-books", tags=["admin-word-books"])


def _row_to_book(row: dict) -> WordBookOut:
    return WordBookOut(
        id=row["id"],
        name=row["name"],
        description=row["description"],
        cover_emoji=row["cover_emoji"] or "📘",
        word_count=row["word_count"] or 0,
        is_active=bool(row["is_active"]),
        sort_order=row["sort_order"] or 0,
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]) if row["updated_at"] else None,
    )


async def _refresh_word_count(db, book_id: int) -> None:
    await db.execute(
        """
        UPDATE word_books
        SET word_count = (SELECT COUNT(*) FROM word_book_entries WHERE book_id = ?),
            updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (book_id, book_id),
    )


# ---------------------------------------------------------------------------
# Books
# ---------------------------------------------------------------------------

@router.get("", response_model=List[WordBookOut])
async def list_books(_: dict = Depends(get_current_admin)) -> List[WordBookOut]:
    async with get_db() as db:
        async with db.execute(
            """
            SELECT id, name, description, cover_emoji, word_count, is_active,
                   sort_order, created_at, updated_at
            FROM word_books ORDER BY sort_order, id
            """
        ) as cur:
            rows = await cur.fetchall()
    return [_row_to_book(dict(r)) for r in rows]


@router.post("", response_model=WordBookOut)
async def create_book(
    body: WordBookCreate,
    _: dict = Depends(get_current_admin),
) -> WordBookOut:
    async with get_db() as db:
        try:
            cursor = await db.execute(
                """
                INSERT INTO word_books (name, description, cover_emoji, sort_order)
                VALUES (?, ?, ?, ?)
                """,
                (body.name.strip(), body.description, body.cover_emoji or "📘", body.sort_order),
            )
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="同名词书已存在")
        book_id = cursor.lastrowid
        await db.commit()
        async with db.execute(
            "SELECT id, name, description, cover_emoji, word_count, is_active, "
            "sort_order, created_at, updated_at FROM word_books WHERE id = ?",
            (book_id,),
        ) as cur:
            row = await cur.fetchone()
    return _row_to_book(dict(row))


@router.patch("/{book_id}", response_model=WordBookOut)
async def update_book(
    book_id: int,
    body: WordBookUpdate,
    _: dict = Depends(get_current_admin),
) -> WordBookOut:
    fields = []
    params: list = []
    if body.name is not None:
        fields.append("name = ?"); params.append(body.name.strip())
    if body.description is not None:
        fields.append("description = ?"); params.append(body.description)
    if body.cover_emoji is not None:
        fields.append("cover_emoji = ?"); params.append(body.cover_emoji)
    if body.sort_order is not None:
        fields.append("sort_order = ?"); params.append(body.sort_order)
    if body.is_active is not None:
        fields.append("is_active = ?"); params.append(1 if body.is_active else 0)
    if not fields:
        raise HTTPException(status_code=400, detail="无可更新字段")
    fields.append("updated_at = CURRENT_TIMESTAMP")
    params.append(book_id)

    async with get_db() as db:
        try:
            await db.execute(
                f"UPDATE word_books SET {', '.join(fields)} WHERE id = ?",
                params,
            )
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="同名词书已存在")
        await db.commit()
        async with db.execute(
            "SELECT id, name, description, cover_emoji, word_count, is_active, "
            "sort_order, created_at, updated_at FROM word_books WHERE id = ?",
            (book_id,),
        ) as cur:
            row = await cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="词书不存在")
    return _row_to_book(dict(row))


@router.delete("/{book_id}")
async def delete_book(book_id: int, _: dict = Depends(get_current_admin)):
    async with get_db() as db:
        await db.execute("DELETE FROM word_book_entries WHERE book_id = ?", (book_id,))
        cursor = await db.execute("DELETE FROM word_books WHERE id = ?", (book_id,))
        await db.commit()
    return {"success": True, "deleted": cursor.rowcount}


# ---------------------------------------------------------------------------
# Entries
# ---------------------------------------------------------------------------

@router.get("/{book_id}/entries", response_model=List[WordBookEntryOut])
async def list_entries(
    book_id: int, _: dict = Depends(get_current_admin)
) -> List[WordBookEntryOut]:
    async with get_db() as db:
        async with db.execute(
            "SELECT id, word, order_index FROM word_book_entries "
            "WHERE book_id = ? ORDER BY order_index, id",
            (book_id,),
        ) as cur:
            rows = await cur.fetchall()
    return [WordBookEntryOut(id=r["id"], word=r["word"], order_index=r["order_index"]) for r in rows]


async def _add_words_to_book(db, book_id: int, words: List[str]) -> tuple[int, int]:
    """Insert a list of words, dedup + return (added, skipped)."""
    async with db.execute(
        "SELECT MAX(order_index) AS m FROM word_book_entries WHERE book_id = ?",
        (book_id,),
    ) as cur:
        row = await cur.fetchone()
    next_idx = (int(row["m"] or 0) + 1) if row else 1

    added = 0
    skipped = 0
    seen_in_batch = set()
    for raw in words:
        word = (raw or "").strip().lower()
        if not word or word in seen_in_batch:
            continue
        seen_in_batch.add(word)
        try:
            await db.execute(
                "INSERT INTO word_book_entries (book_id, word, order_index) VALUES (?, ?, ?)",
                (book_id, word, next_idx),
            )
            added += 1
            next_idx += 1
        except sqlite3.IntegrityError:
            skipped += 1
    return added, skipped


@router.post("/{book_id}/entries", response_model=WordBookEntriesAddResult)
async def add_entries(
    book_id: int,
    body: WordBookEntriesAdd,
    _: dict = Depends(get_current_admin),
) -> WordBookEntriesAddResult:
    async with get_db() as db:
        async with db.execute("SELECT id FROM word_books WHERE id = ?", (book_id,)) as cur:
            book = await cur.fetchone()
        if not book:
            raise HTTPException(status_code=404, detail="词书不存在")
        added, skipped = await _add_words_to_book(db, book_id, body.words)
        await _refresh_word_count(db, book_id)
        async with db.execute(
            "SELECT word_count FROM word_books WHERE id = ?", (book_id,)
        ) as cur:
            row = await cur.fetchone()
        await db.commit()
    return WordBookEntriesAddResult(
        added=added,
        skipped=skipped,
        total=int(row["word_count"]) if row else 0,
    )


@router.post("/{book_id}/import-excel", response_model=WordBookEntriesAddResult)
async def import_excel(
    book_id: int,
    file: UploadFile = File(...),
    _: dict = Depends(get_current_admin),
) -> WordBookEntriesAddResult:
    content = await file.read()
    try:
        wb = openpyxl.load_workbook(io.BytesIO(content))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Excel 解析失败: {exc}")
    ws = wb.active
    words: List[str] = []
    for row in ws.iter_rows(min_row=1, values_only=True):
        if row and row[0]:
            word = str(row[0]).strip().lower()
            if word:
                words.append(word)

    if not words:
        return WordBookEntriesAddResult(added=0, skipped=0, total=0)

    async with get_db() as db:
        async with db.execute("SELECT id FROM word_books WHERE id = ?", (book_id,)) as cur:
            book = await cur.fetchone()
        if not book:
            raise HTTPException(status_code=404, detail="词书不存在")
        added, skipped = await _add_words_to_book(db, book_id, words)
        await _refresh_word_count(db, book_id)
        async with db.execute(
            "SELECT word_count FROM word_books WHERE id = ?", (book_id,)
        ) as cur:
            row = await cur.fetchone()
        await db.commit()
    return WordBookEntriesAddResult(
        added=added, skipped=skipped, total=int(row["word_count"]) if row else 0
    )


@router.delete("/{book_id}/entries/{entry_id}")
async def delete_entry(
    book_id: int,
    entry_id: int,
    _: dict = Depends(get_current_admin),
):
    async with get_db() as db:
        cursor = await db.execute(
            "DELETE FROM word_book_entries WHERE id = ? AND book_id = ?",
            (entry_id, book_id),
        )
        await _refresh_word_count(db, book_id)
        await db.commit()
    return {"success": True, "deleted": cursor.rowcount}


# ---------------------------------------------------------------------------
# Cache preheat (SSE)
# ---------------------------------------------------------------------------

async def _get_cache_status(db, phrase: str) -> str:
    async with db.execute(
        "SELECT result, audio_data FROM lookup_cache WHERE phrase = ?", (phrase,)
    ) as cur:
        row = await cur.fetchone()
    if not row or not row["result"]:
        return "none"
    if row["audio_data"]:
        return "full"
    return "text_only"


@router.post("/{book_id}/preheat")
async def preheat_book(
    book_id: int,
    _: dict = Depends(get_current_admin),
):
    """Stream cache preheat progress for every word in a book."""
    async with get_db() as db:
        async with db.execute(
            "SELECT word FROM word_book_entries WHERE book_id = ? ORDER BY order_index, id",
            (book_id,),
        ) as cur:
            rows = await cur.fetchall()
    words = [r["word"] for r in rows]

    if not words:
        async def empty_stream():
            yield f'data: {json.dumps({"done": True, "summary": {"total": 0, "skipped": 0, "cached": 0, "failed": 0}})}\n\n'
        return StreamingResponse(empty_stream(), media_type="text/event-stream")

    async with get_db() as db:
        none_words: list[str] = []
        text_only_words: list[str] = []
        full_words: list[str] = []
        for word in words:
            status = await _get_cache_status(db, word)
            if status == "full":
                full_words.append(word)
            elif status == "text_only":
                text_only_words.append(word)
            else:
                none_words.append(word)

    async def event_stream():
        for word in full_words:
            yield f'data: {json.dumps({"phrase": word, "status": "skipped"})}\n\n'

        semaphore = asyncio.Semaphore(5)
        cached_count = 0
        failed_count = 0

        async def process_full(word: str):
            async with semaphore:
                try:
                    result_text = await asyncio.wait_for(lookup_word(word), timeout=45.0)
                    json.loads(result_text)
                except Exception as exc:
                    return {"phrase": word, "status": "error", "message": str(exc)}
                try:
                    audio_data = await asyncio.wait_for(generate_tts_audio(word), timeout=30.0)
                except Exception as exc:
                    return {"phrase": word, "status": "error", "message": f"翻译成功但音频失败: {exc}"}
                try:
                    async with get_db() as db:
                        await db.execute(
                            "INSERT OR REPLACE INTO lookup_cache (phrase, result, audio_data) VALUES (?, ?, ?)",
                            (word, result_text, audio_data),
                        )
                        await db.commit()
                except Exception as exc:
                    return {"phrase": word, "status": "error", "message": str(exc)}
                return {"phrase": word, "status": "cached"}

        async def process_audio(word: str):
            async with semaphore:
                try:
                    audio_data = await asyncio.wait_for(generate_tts_audio(word), timeout=30.0)
                except Exception as exc:
                    return {"phrase": word, "status": "error", "message": str(exc)}
                try:
                    async with get_db() as db:
                        await db.execute(
                            "UPDATE lookup_cache SET audio_data = ? WHERE phrase = ?",
                            (audio_data, word),
                        )
                        await db.commit()
                except Exception as exc:
                    return {"phrase": word, "status": "error", "message": str(exc)}
                return {"phrase": word, "status": "cached"}

        all_jobs = [(w, process_full) for w in none_words] + [
            (w, process_audio) for w in text_only_words
        ]
        BATCH = 50
        for i in range(0, len(all_jobs), BATCH):
            batch = all_jobs[i:i + BATCH]
            tasks = [asyncio.create_task(p(w)) for w, p in batch]
            for completed in asyncio.as_completed(tasks):
                result = await completed
                if result["status"] == "cached":
                    cached_count += 1
                elif result["status"] == "error":
                    failed_count += 1
                yield f'data: {json.dumps(result)}\n\n'

        summary = {
            "total": len(words),
            "skipped": len(full_words),
            "cached": cached_count,
            "failed": failed_count,
        }
        yield f'data: {json.dumps({"done": True, "summary": summary})}\n\n'

    return StreamingResponse(event_stream(), media_type="text/event-stream")
