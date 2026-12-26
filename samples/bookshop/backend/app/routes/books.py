"""Endpoints for browsing books."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from app.database import get_session
from app.models import Book

router = APIRouter(prefix="/books")


@router.get("")
def list_books(search: str = "", session=Depends(get_session)):
    """List books, optionally only those whose title contains the search text."""
    query = select(Book)
    if search:
        query = query.where(Book.title.contains(search))
    return session.scalars(query).all()


@router.get("/{book_id}")
def read_book(book_id: int, session=Depends(get_session)):
    """Return one book, or a 404 error when it does not exist."""
    book = session.get(Book, book_id)
    if book is None:
        raise HTTPException(status_code=404, detail="Book not found")
    return book
