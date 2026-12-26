"""Starts the bookshop API and connects its routes."""

from fastapi import FastAPI

from app.database import create_tables
from app.routes import accounts, books, orders

app = FastAPI(title="Bookshop")
app.include_router(books.router, prefix="/api")
app.include_router(orders.router, prefix="/api")
app.include_router(accounts.router, prefix="/api")


@app.on_event("startup")
def prepare_database():
    """Create any missing tables before the first request arrives."""
    create_tables()


@app.get("/health")
def health():
    return {"status": "ok"}
