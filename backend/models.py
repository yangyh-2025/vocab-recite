from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime


class WordCreate(BaseModel):
    words: List[str]


class WordOut(BaseModel):
    id: int
    word: str
    gen_count: int
    created_at: str


class WordImportResponse(BaseModel):
    added: int
    skipped: int
    words: List[str]


class ArticleConfig(BaseModel):
    word_ids: List[int]
    word_count: Optional[int] = None
    genre: str
    theme: str
    word_level: str


class ArticleOut(BaseModel):
    id: int
    title: str
    content: str
    translation: str
    word_ids: str
    word_level: str
    genre: str
    theme: str
    word_count: int
    tts_voice: Optional[str]
    created_at: str


class LookupRequest(BaseModel):
    phrase: str


class CachePreloadRequest(BaseModel):
    words: list[str]


class SettingsUpdate(BaseModel):
    key: str
    value: str


class SettingsOut(BaseModel):
    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_model: str = ""
    tts_api_key: str = ""
    tts_base_url: str = ""
    tts_model: str = ""
    tts_voice: str = "Chloe"
