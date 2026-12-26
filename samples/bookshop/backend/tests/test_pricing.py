from app.services.pricing import bulk_discount, order_total, subtotal


class FakeBook:
    def __init__(self, price_cents):
        self.price_cents = price_cents


def test_subtotal_adds_prices():
    assert subtotal([500, 1000, 300]) == 1800


def test_small_orders_pay_shipping():
    assert order_total([(FakeBook(1000), 1)]) == 1499


def test_ten_copies_get_a_discount():
    assert bulk_discount(10) == 0.15
