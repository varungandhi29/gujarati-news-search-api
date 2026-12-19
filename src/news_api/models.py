"""Pydantic validation schemas and domain constants for the Gujarati news portal."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class Category(str, Enum):
    politics = "politics"
    business = "business"
    sports = "sports"
    culture = "culture"
    technology = "technology"
    education = "education"
    health = "health"
    weather = "weather"


class District(str, Enum):
    ahmedabad = "ahmedabad"
    surat = "surat"
    vadodara = "vadodara"
    rajkot = "rajkot"
    gandhinagar = "gandhinagar"
    bhavnagar = "bhavnagar"
    jamnagar = "jamnagar"
    junagadh = "junagadh"
    kutch = "kutch"
    anand = "anand"


class ArticleStatus(str, Enum):
    draft = "draft"
    published = "published"
    archived = "archived"


class UserRole(str, Enum):
    reader = "reader"
    editor = "editor"
    admin = "admin"


class SortBy(str, Enum):
    published_at = "published_at"
    views_count = "views_count"
    relevance = "relevance"


class SortDir(str, Enum):
    desc = "desc"
    asc = "asc"


class LoginRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64, examples=["editor"])
    password: str = Field(min_length=6, max_length=128, examples=["Editor@2026"])


class RegisterUserRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=6, max_length=128)
    role: UserRole = UserRole.reader


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: dict[str, Any]


class ArticleCreateRequest(BaseModel):
    slug: str = Field(min_length=3, max_length=160, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    headline_gu: str = Field(min_length=5, max_length=300)
    headline_en: str = Field(min_length=5, max_length=300)
    summary_gu: str = Field(min_length=10, max_length=600)
    body_gu: str = Field(min_length=20, max_length=20000)
    category: Category
    district: District
    author: str = Field(min_length=2, max_length=120)
    status: ArticleStatus = ArticleStatus.draft
    is_breaking: bool = False
    tags: list[str] = Field(default_factory=list, max_length=10)


class ArticleUpdateRequest(BaseModel):
    headline_gu: str | None = Field(default=None, min_length=5, max_length=300)
    headline_en: str | None = Field(default=None, min_length=5, max_length=300)
    summary_gu: str | None = Field(default=None, min_length=10, max_length=600)
    body_gu: str | None = Field(default=None, min_length=20, max_length=20000)
    category: Category | None = None
    district: District | None = None
    author: str | None = Field(default=None, min_length=2, max_length=120)
    status: ArticleStatus | None = None
    is_breaking: bool | None = None
    tags: list[str] | None = Field(default=None, max_length=10)
    expected_version: int | None = Field(default=None, ge=0)
