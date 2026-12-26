"""Endpoints for creating an account and signing in."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from app.database import get_session
from app.models import Customer
from app.security import hash_password, issue_token, verify_password

router = APIRouter(prefix="/accounts")


class Credentials(BaseModel):
    email: str
    password: str


@router.post("/register")
def register(credentials: Credentials, session=Depends(get_session)):
    """Create an account and sign the new customer in."""
    customer = Customer(email=credentials.email, password_hash=hash_password(credentials.password))
    session.add(customer)
    session.commit()
    return {"token": issue_token(customer.id)}


@router.post("/login")
def login(credentials: Credentials, session=Depends(get_session)):
    """Check the email and password, then hand out a sign-in token."""
    customer = session.scalar(select(Customer).where(Customer.email == credentials.email))
    if customer is None or not verify_password(credentials.password, customer.password_hash):
        raise HTTPException(status_code=401, detail="Wrong email or password")
    return {"token": issue_token(customer.id)}
