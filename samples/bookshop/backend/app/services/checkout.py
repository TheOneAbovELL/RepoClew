"""The checkout: checks stock, takes payment and stores the order."""

from app.models import Book, Order, OrderItem
from app.services.payments import charge_card
from app.services.pricing import order_total


class OutOfStock(Exception):
    """A book in the cart is not available in the wanted quantity."""


def reserve_stock(session, lines):
    """Take the wanted copies out of stock, or stop if there are not enough."""
    reserved = []
    for line in lines:
        book = session.get(Book, line.book_id)
        if book is None or book.stock < line.quantity:
            raise OutOfStock(f"Book {line.book_id} is out of stock")
        book.stock -= line.quantity
        reserved.append((book, line.quantity))
    return reserved


def place_order(session, customer_id: int, lines, card_token: str) -> Order:
    """Turn a cart into a paid order."""
    reserved = reserve_stock(session, lines)
    total = order_total(reserved)
    charge_card(card_token, total)
    order = Order(customer_id=customer_id, total_cents=total)
    order.items = [OrderItem(book_id=book.id, quantity=quantity) for book, quantity in reserved]
    session.add(order)
    session.commit()
    return order
