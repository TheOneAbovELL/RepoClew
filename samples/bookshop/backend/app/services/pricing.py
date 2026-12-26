"""Works out what an order costs."""

FREE_SHIPPING_FROM = 5000
SHIPPING_CENTS = 499


def subtotal(prices):
    """Add up a list of prices."""
    total = 0
    for price in prices:
        total += price
    return total


def bulk_discount(quantity: int) -> float:
    """Give a discount for buying many copies of the same book."""
    if quantity >= 10:
        return 0.15
    elif quantity >= 5:
        return 0.05
    else:
        return 0.0


def order_total(lines) -> int:
    """Calculate the full price of an order in cents, including shipping."""
    prices = []
    for book, quantity in lines:
        discount = bulk_discount(quantity)
        prices.append(round(book.price_cents * quantity * (1 - discount)))
    total = subtotal(prices)
    if total < FREE_SHIPPING_FROM:
        total += SHIPPING_CENTS
    return total
