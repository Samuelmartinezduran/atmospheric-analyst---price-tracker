"""Lo que impide avisos y lecturas duplicadas cuando dos procesos trabajan a la vez."""

from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.db.models import Alert, Product
from app.services import alert_service
from app.services.price_check_service import check_products, try_lock_product
from app.services.product_service import ProductBusyError, update_product, upsert_product
from tests.conftest import ok

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


@pytest.fixture()
def email_on(monkeypatch):
    monkeypatch.setattr(alert_service.get_settings(), "email_enabled", True)


def add_alerts(session, user, count: int) -> list[int]:
    product = upsert_product(session, "https://www.amazon.es/dp/B0DTHV8THW", Decimal("100"), owner=user).product
    ids = []
    for n in range(count):
        alert = Alert(
            user_id=user.id,
            product_id=product.id,
            email_to=f"aviso{n}@example.com",
            desired_price=Decimal("100"),
            triggered_price=Decimal("90"),
            currency="EUR",
            status="pending",
            attempts=0,
            triggered_at=NOW,
        )
        session.add(alert)
        session.flush()
        ids.append(alert.id)
    session.commit()
    return ids


def test_two_deliverers_never_send_the_same_alert(pg_factory, pg_session, pg_user, email_on, monkeypatch) -> None:
    """El worker y un `worker --once` a mano a la vez.

    Antes, el primer envío hacía commit y soltaba los bloqueos de TODAS las alertas
    seleccionadas: el segundo proceso cogía las que aún no se habían enviado y salían dos correos.
    """
    add_alerts(pg_session, pg_user, 3)
    sent: list[str] = []
    second_ran = []

    def send(**kwargs) -> None:
        sent.append(kwargs["to_email"])
        # Mientras el primer proceso envía la segunda alerta, arranca otro.
        if len(sent) == 2 and not second_ran:
            second_ran.append(True)
            with pg_factory() as other:
                alert_service.deliver_pending_alerts(other, now=NOW)

    monkeypatch.setattr(alert_service, "send_price_alert_email", send)
    alert_service.deliver_pending_alerts(pg_session, now=NOW)

    assert second_ran
    assert sorted(sent) == ["aviso0@example.com", "aviso1@example.com", "aviso2@example.com"]
    statuses = pg_session.scalars(select(Alert.status)).all()
    assert statuses == ["sent", "sent", "sent"]


def test_a_product_being_checked_is_skipped_by_the_other_process(pg_factory, pg_session, pg_user) -> None:
    product = upsert_product(pg_session, "https://www.amazon.es/dp/B0DTHV8THW", Decimal("100"), owner=pg_user).product
    product_id = product.id
    pg_session.commit()

    with pg_factory() as holder:
        assert try_lock_product(holder, product_id)
        summary = check_products(pg_session, [product_id], fetch=lambda _p: ok("90"))
        assert summary.skipped == 1
        assert summary.alerts_created == 0
        with pytest.raises(ProductBusyError):
            update_product(pg_session, product_id, pg_user, desired_price=Decimal("80"))
        holder.rollback()

    summary = check_products(pg_session, [product_id], fetch=lambda _p: ok("90"))
    assert summary.checked_ok == 1
    assert summary.alerts_created == 1
    assert pg_session.get(Product, product_id).last_price == Decimal("90.00")


def test_adding_the_same_link_twice_at_once_keeps_one_product(pg_factory, pg_session, pg_user, monkeypatch) -> None:
    """Un doble clic en «Añadir»: la segunda petición choca con la restricción única. Antes, 500."""
    from app.db.models import User

    url = "https://www.amazon.es/dp/B0DTHV8THW"
    original = pg_session.scalar
    raced = []

    def scalar_then_race(*args, **kwargs):
        result = original(*args, **kwargs)
        if not raced:
            raced.append(True)
            with pg_factory() as other:
                upsert_product(other, url, Decimal("90"), owner=other.get(User, pg_user.id))
        return result

    monkeypatch.setattr(pg_session, "scalar", scalar_then_race)
    result = upsert_product(pg_session, url, Decimal("80"), owner=pg_user)

    assert result.created is False
    assert result.product.desired_price == Decimal("80.00")
    assert pg_session.scalars(select(Product.id)).all() == [result.product.id]
