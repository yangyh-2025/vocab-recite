import sqlite3
from fastapi import APIRouter, UploadFile, File
from database import get_db
from models import WordCreate, WordOut, WordImportResponse
from typing import List, Optional
import openpyxl
import io

router = APIRouter(prefix="/api/words", tags=["words"])


@router.post("/batch")
async def create_words(data: WordCreate):
    added = []
    skipped = []
    async with get_db() as db:
        for word in data.words:
            word = word.strip().lower()
            if not word:
                continue
            try:
                await db.execute(
                    "INSERT INTO words (word) VALUES (?)", (word,)
                )
                added.append(word)
            except sqlite3.IntegrityError:
                skipped.append(word)
        await db.commit()
    return WordImportResponse(added=len(added), skipped=len(skipped), words=added)


@router.post("/import-excel")
async def import_excel(file: UploadFile = File(...)):
    content = await file.read()
    wb = openpyxl.load_workbook(io.BytesIO(content))
    ws = wb.active
    words = []
    for row in ws.iter_rows(min_row=1, values_only=True):
        if row and row[0]:
            word = str(row[0]).strip().lower()
            if word:
                words.append(word)

    added = []
    skipped = []
    async with get_db() as db:
        for word in words:
            try:
                await db.execute(
                    "INSERT INTO words (word) VALUES (?)", (word,)
                )
                added.append(word)
            except sqlite3.IntegrityError:
                skipped.append(word)
        await db.commit()
    return WordImportResponse(added=len(added), skipped=len(skipped), words=added)


ALLOWED_SORT_COLUMNS = {"id", "word", "gen_count", "created_at"}

@router.get("")
async def list_words(search: Optional[str] = None, sort: Optional[str] = "id"):
    async with get_db() as db:
        query = "SELECT * FROM words"
        params = []
        if search:
            query += " WHERE word LIKE ?"
            params.append(f"%{search.lower()}%")
        sort_col = sort if sort in ALLOWED_SORT_COLUMNS else "id"
        query += f" ORDER BY {sort_col}"
        async with db.execute(query, params) as cursor:
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]


@router.delete("/{word_id}")
async def delete_word(word_id: int):
    async with get_db() as db:
        await db.execute("DELETE FROM words WHERE id = ?", (word_id,))
        await db.commit()
    return {"success": True}
