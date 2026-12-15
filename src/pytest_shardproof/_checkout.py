import pytest


@pytest.mark.parametrize("quantity", range(1, 101))
def test_checkout(quantity: int) -> None:
    unit_price = 250
    cart = [unit_price] * quantity
    assert sum(cart) == unit_price * quantity
