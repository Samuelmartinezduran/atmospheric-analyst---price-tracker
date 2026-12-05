"""Las consultas del panel (ventanas, subconsultas correlacionadas, agregados) en Postgres.

Los tests de la API usan SQLite; aquí se repasan las mismas rutas contra Postgres, que es
lo que corre en Docker, para que una consulta que solo funciona en SQLite no llegue a producción.
"""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.api.routes.products import get_price_checker
from app.db.session import get_db_session
from app.main import create_app
from app.services.price_check_service import check_products
from tests.conftest import ok, out_of_stock
from tests.integration.test_api import csrf, sign_up


@pytest.fixture()
def pg_client(pg_factory) -> TestClient:
    prices = {
        "https://www.amazon.es/dp/B000000001": [ok("120"), out_of_stock(), ok("95")],
        "https://www.amazon.es/dp/B000000002": [ok("50")],
    }
    application = create_app(run_lifespan=False)

    def db() -> Iterator:
        with pg_factory() as session:
            yield session

    def fetch(product):
        outcomes = prices[product.url]
        return outcomes.pop(0) if len(outcomes) > 1 else outcomes[0]

    application.dependency_overrides[get_db_session] = db
    application.dependency_overrides[get_price_checker] = lambda: (
        lambda session, ids: check_products(session, ids, fetch=fetch)
    )
    return TestClient(application)


def test_dashboard_queries_work_on_postgres(pg_client) -> None:
    client = pg_client
    sign_up(client, "persona@example.com")
    ids = []
    for url, target in (("https://www.amazon.es/dp/B000000001", 100), ("https://www.amazon.es/dp/B000000002", 40)):
        response = client.post("/api/products", json={"url": url, "desired_price": target}, headers=csrf(client))
        assert response.status_code == 201, response.text
        ids.append(response.json()["id"])
    first = ids[0]
    for _ in range(2):
        assert client.post(f"/api/products/{first}/check", headers=csrf(client)).status_code == 200

    products = {p["id"]: p for p in client.get("/api/products").json()}
    assert [price for _, price in products[first]["spark"]] == [120.0, 95.0]
    assert products[first]["previous_price"] == 120.0
    assert products[first]["stats"]["lowest_price"] == 95.0
    assert products[first]["stats"]["checks_count"] == 2
    assert client.get(f"/api/products/{first}").json()["spark"] == products[first]["spark"]

    readings = client.get(f"/api/readings?product_id={first}&limit=200").json()
    assert [(r["price"], r["previous_price"]) for r in readings] == [(95.0, 120.0), (None, 120.0), (120.0, None)]

    summary = client.get("/api/summary").json()
    assert summary["products"]["below_target"] == 1
    assert summary["products"]["above_target"] == 1
    assert summary["alerts"]["pending"] == 1
    assert summary["checks_24h"] == 4
