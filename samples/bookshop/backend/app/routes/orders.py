"""Endpoints for placing and reading orders."""

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

from app.database import get_session
from app.models import Order
from app.security import customer_for_token
from app.services.checkout import OutOfStock, place_order

router = APIRouter(prefix="/orders")


class CartLine(BaseModel):
    """One line of the shopping cart sent by the browser."""

    book_id: int
    quantity: int


class CheckoutRequest(BaseModel):
    lines: list[CartLine]
    card_token: str


def current_customer(authorization: str = Header("")) -> int:
    """Work out who is making the request from the Authorization header."""
    customer_id = customer_for_token(authorization.removeprefix("Bearer "))
    if customer_id is None:
        raise HTTPException(status_code=401, detail="Please sign in")
    return customer_id


@router.post("")
def create_order(request: CheckoutRequest, customer_id: int = Depends(current_customer), session=Depends(get_session)):
    """Place an order for everything in the cart."""
    try:
        order = place_order(session, customer_id, request.lines, request.card_token)
    except OutOfStock as error:
        raise HTTPException(status_code=409, detail=str(error))
    return {"id": order.id, "total_cents": order.total_cents}


@router.get("/{order_id}")
def read_order(order_id: int, customer_id: int = Depends(current_customer), session=Depends(get_session)):
    """Return an order, but only to the customer who placed it."""
    order = session.get(Order, order_id)
    if order is None or order.customer_id != customer_id:
        raise HTTPException(status_code=404, detail="Order not found")
    return order
