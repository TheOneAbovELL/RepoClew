"""Request bodies. Responses are plain dictionaries shaped by the serialisers in each router."""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, SecretStr, StringConstraints, model_validator

from ..services.github import valid_ref

Level = Literal["beginner", "learner", "intermediate", "advanced", "deep"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


def _email(v: str) -> str:
    v = v.strip().lower()
    if len(v) > 320 or not re.fullmatch(r"[^@\s,;<>\"]+@[^@\s,;<>\"]+\.[^@\s,;<>\"]{2,}", v):
        raise ValueError("Enter a valid email address.")
    return v


def _password(v: str) -> str:
    if len(v) < 10:
        raise ValueError("Use at least 10 characters.")
    if len(set(v)) < 5:
        raise ValueError("That password is too easy to guess.")
    return v


def _branch(v: str) -> str:
    if not valid_ref(v):
        raise ValueError("That is not a valid branch name.")
    return v


Email = Annotated[str, AfterValidator(_email)]
NewPassword = Annotated[str, Field(max_length=200), AfterValidator(_password)]


class Register(BaseModel):
    email: Email
    password: NewPassword
    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""


class Forgot(BaseModel):
    email: Email


class Reset(BaseModel):
    token: str = Field(min_length=20, max_length=100)
    password: NewPassword


class Verify(BaseModel):
    token: str = Field(min_length=20, max_length=100)


class Login(BaseModel):
    email: Email
    password: str = Field(max_length=200)


class ProfileUpdate(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = None
    preferences: dict[Annotated[str, StringConstraints(max_length=40)], str | int | bool | float] | None = Field(default=None, max_length=40)


class PasswordChange(BaseModel):
    current: str = Field(max_length=200)
    new: NewPassword


class AccountDelete(BaseModel):
    password: str = Field(max_length=200)


class ProjectIn(BaseModel):
    name: Name
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=600)] = ""


class ProjectPatch(BaseModel):
    name: Name | None = None
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=600)] | None = None


class GithubImport(BaseModel):
    repository: str = Field(min_length=3, max_length=300)
    branch: Annotated[str, AfterValidator(_branch)] = ""


class RepositoryPatch(BaseModel):
    name: Name | None = None
    ai_enabled: bool | None = None


class Selection(BaseModel):
    path: str = Field(max_length=1000)
    start: int = Field(ge=1, le=10_000_000)
    end: int = Field(ge=1, le=10_000_000)


class ExplainIn(Selection):
    level: Level = "beginner"
    whole_file: bool = False
    ai: bool = True


class AskIn(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=4000)]
    selection: Selection | None = None
    ai: bool = True


class AnswerIn(BaseModel):
    question: str = Field(max_length=10)
    choice: int = Field(ge=0, le=10)


class LessonDone(BaseModel):
    done: bool


class NoteIn(Selection):
    text: str = Field(default="", max_length=4000)


class NotePatch(BaseModel):
    text: str | None = Field(None, max_length=4000)
    shared: bool | None = None


class TokenIn(BaseModel):
    token: Annotated[str, StringConstraints(strip_whitespace=True, min_length=20, max_length=300, pattern=r"^[\w-]+$")]


class DocumentIn(BaseModel):
    kind: Literal["overview", "onboarding", "architecture", "modules", "reference", "api", "data", "flows", "changes"]
    ai: bool = True


class ProviderIn(BaseModel):
    vendor: str = Field(max_length=20)
    base_url: str = Field("", max_length=300)
    key: SecretStr = Field(SecretStr(""), max_length=500)


class ProviderPatch(BaseModel):
    key: SecretStr | None = Field(None, min_length=1, max_length=500)
    model: str | None = Field(None, max_length=160)
    fast_model: str | None = Field(None, max_length=160)
    enabled: bool | None = None
    fallback: bool | None = None
    first: bool | None = None  # move it to the top
    input_tokens: int | None = Field(None, ge=0, le=500_000)
    daily_tokens: int | None = Field(None, ge=0, le=1_000_000_000)


def _written(v: str) -> str:
    """Text that a person wrote, without control characters. PostgreSQL refuses some of them."""
    return "".join(c for c in v if c in "\n\t" or ord(c) >= 32 and ord(c) != 127).strip()


TourTitle = Annotated[str, Field(max_length=160), AfterValidator(_written), StringConstraints(min_length=1)]
TourText = Annotated[str, Field(max_length=2000), AfterValidator(_written)]


class RenameIn(BaseModel):
    symbol_id: int = Field(ge=1, le=2**53)
    name: str = Field(min_length=1, max_length=200)
    everything: bool = False


class TourStopIn(BaseModel):
    title: TourTitle
    text: TourText = ""
    question: Annotated[str, Field(max_length=300), AfterValidator(_written)] = ""
    path: str = Field("", max_length=1000)
    line: int = Field(1, ge=1, le=10_000_000)
    end: int = Field(1, ge=1, le=10_000_000)
    was: str = Field("", max_length=1000)  # the path of a saved stop whose place has gone, to keep it when a tour is edited


class TourIn(BaseModel):
    title: TourTitle
    text: TourText = ""
    stops: list[TourStopIn] = Field(min_length=1, max_length=40)


class TourPatch(BaseModel):
    title: TourTitle | None = None
    text: TourText | None = None
    stops: list[TourStopIn] | None = Field(None, min_length=1, max_length=40)
    shared: bool | None = None


def _place(v: str) -> str:
    v = v.replace("\\", "/").strip().strip("/")
    if not v or ".." in v.split("/") or v.count("*") > 8 or v.count("**") > 3:
        raise ValueError("Enter a path of the repository. * stands for a part of a name, ** for any folders.")
    return v


RulePlace = Annotated[str, Field(max_length=300), AfterValidator(_place)]


class Rule(BaseModel):
    kind: Literal["never", "only", "no-circles"]
    from_: RulePlace = Field(alias="from")
    to: list[RulePlace] = Field(default_factory=list, max_length=20)
    why: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    tests: bool = False

    @model_validator(mode="after")
    def _complete(self) -> Rule:
        if self.kind == "never" and not self.to:
            raise ValueError("Say what it must not rely on.")
        return self


class RulesIn(BaseModel):
    rules: list[Rule] = Field(max_length=100)


class PullIn(BaseModel):
    pull: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class DiffIn(BaseModel):
    diff: str = Field(min_length=1, max_length=600_000)
