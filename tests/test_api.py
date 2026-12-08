"""HTTP behaviour for the transfer API."""

from collections.abc import Generator
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.main import app, get_db
from app.models import Customer, Recipient, Transfer


@dataclass
class Books:
    tendai_id: int
    rudo_id: int
    grace_id: int
    sekai_id: int


@pytest.fixture
def books(session: Session) -> Books:
    """Two customers. Grace is Tendai's recipient. Sekai is Rudo's."""
    tendai = Customer(
        full_name="Tendai Moyo",
        email="tendai.moyo@example.com",
        phone="+263772100001",
    )
    rudo = Customer(
        full_name="Rudo Ndlovu",
        email="rudo.ndlovu@example.com",
        phone="+263712300002",
    )
    session.add_all([tendai, rudo])
    session.flush()

    grace = Recipient(
        customer_id=tendai.id,
        full_name="Grace Moyo",
        account_number="0774111001",
        bank_or_wallet="EcoCash",
    )
    sekai = Recipient(
        customer_id=rudo.id,
        full_name="Sekai Ndlovu",
        account_number="0774222002",
        bank_or_wallet="InnBucks",
    )
    session.add_all([grace, sekai])
    session.flush()
    return Books(tendai.id, rudo.id, grace.id, sekai.id)


@pytest.fixture
def client(session: Session) -> Generator[TestClient, None, None]:
    def override() -> Generator[Session, None, None]:
        yield session

    app.dependency_overrides[get_db] = override
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_health_is_ok(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_reports_a_database_outage() -> None:
    class Down:
        def execute(self, statement: object) -> None:
            raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    def override() -> Generator[Down, None, None]:
        yield Down()

    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as test_client:
            response = test_client.get("/health")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    assert "database unavailable" in response.json()["detail"]
    assert "connection refused" in response.json()["detail"]


def test_post_transfer_creates_a_pending_transfer(client: TestClient, books: Books) -> None:
    # 3% of 50.00 is 1.50, so the minimum fee of 2.00 must be what is stored.
    response = client.post(
        "/transfers",
        json={
            "customerId": books.tendai_id,
            "recipientId": books.grace_id,
            "amount": "50.00",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["customerId"] == books.tendai_id
    assert body["recipientId"] == books.grace_id
    assert body["amount"] == "50.00"
    assert body["fee"] == "2.00"
    assert body["total"] == "52.00"
    assert body["status"] == "PENDING"
    assert isinstance(body["fee"], str)

    fetched = client.get(f"/transfers/{body['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == body


def test_post_transfer_accepts_a_json_number(client: TestClient, books: Books) -> None:
    response = client.post(
        "/transfers",
        json={
            "customerId": books.tendai_id,
            "recipientId": books.grace_id,
            "amount": 100,
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["amount"] == "100.00"
    assert body["fee"] == "3.00"
    assert body["total"] == "103.00"


@pytest.mark.parametrize("amount", ["9.99", "1000.01"])
def test_post_transfer_rejects_an_amount_outside_the_limits(
    client: TestClient,
    books: Books,
    amount: str,
) -> None:
    response = client.post(
        "/transfers",
        json={
            "customerId": books.tendai_id,
            "recipientId": books.grace_id,
            "amount": amount,
        },
    )
    assert response.status_code == 400
    assert "between 10.00 and 1000.00" in response.json()["detail"]


def test_post_transfer_rejects_a_recipient_for_another_customer(
    client: TestClient,
    books: Books,
) -> None:
    response = client.post(
        "/transfers",
        json={
            "customerId": books.tendai_id,
            "recipientId": books.sekai_id,
            "amount": "20.00",
        },
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "recipient does not belong to this customer"


def test_post_transfer_rejects_an_unknown_customer(client: TestClient, books: Books) -> None:
    response = client.post(
        "/transfers",
        json={
            "customerId": 999999,
            "recipientId": books.grace_id,
            "amount": "20.00",
        },
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "customer not found"


def test_cancel_pending_transfer(client: TestClient, books: Books) -> None:
    created = client.post(
        "/transfers",
        json={
            "customerId": books.tendai_id,
            "recipientId": books.grace_id,
            "amount": "20.00",
        },
    )
    transfer_id = created.json()["id"]

    response = client.patch(f"/transfers/{transfer_id}/cancel")
    assert response.status_code == 200
    assert response.json()["id"] == transfer_id
    assert response.json()["status"] == "CANCELLED"

    again = client.patch(f"/transfers/{transfer_id}/cancel")
    assert again.status_code == 409


def test_cancel_rejects_a_transfer_that_is_not_pending(
    client: TestClient,
    session: Session,
    books: Books,
) -> None:
    paid = Transfer(
        customer_id=books.tendai_id,
        recipient_id=books.grace_id,
        amount=Decimal("20.00"),
        fee=Decimal("2.00"),
        total=Decimal("22.00"),
        status="PAID",
    )
    session.add(paid)
    session.flush()

    response = client.patch(f"/transfers/{paid.id}/cancel")
    assert response.status_code == 409
    assert "PAID" in response.json()["detail"]

    fetched = client.get(f"/transfers/{paid.id}")
    assert fetched.status_code == 200
    assert fetched.json()["status"] == "PAID"


def test_cancel_unknown_transfer_is_404(client: TestClient) -> None:
    response = client.patch("/transfers/999999/cancel")
    assert response.status_code == 404
    assert response.json()["detail"] == "transfer not found"


def test_list_transfers_filters_by_status_and_orders_newest_first(
    client: TestClient,
    session: Session,
    books: Books,
) -> None:
    older = Transfer(
        customer_id=books.tendai_id,
        recipient_id=books.grace_id,
        amount=Decimal("20.00"),
        fee=Decimal("2.00"),
        total=Decimal("22.00"),
        status="PAID",
        created_at=datetime(2026, 11, 1, 9, 0, tzinfo=timezone.utc),
    )
    newer = Transfer(
        customer_id=books.tendai_id,
        recipient_id=books.grace_id,
        amount=Decimal("30.00"),
        fee=Decimal("2.00"),
        total=Decimal("32.00"),
        status="PENDING",
        created_at=datetime(2026, 12, 2, 9, 0, tzinfo=timezone.utc),
    )
    session.add_all([older, newer])
    session.flush()

    pending = client.get(
        f"/customers/{books.tendai_id}/transfers",
        params={"status": "PENDING"},
    )
    assert pending.status_code == 200
    assert [row["id"] for row in pending.json()] == [newer.id]
    assert pending.json()[0]["status"] == "PENDING"

    paid = client.get(
        f"/customers/{books.tendai_id}/transfers",
        params={"status": "PAID"},
    )
    assert [row["id"] for row in paid.json()] == [older.id]

    everything = client.get(f"/customers/{books.tendai_id}/transfers")
    assert [row["id"] for row in everything.json()] == [newer.id, older.id]


def test_list_transfers_rejects_an_unknown_status(client: TestClient, books: Books) -> None:
    response = client.get(
        f"/customers/{books.tendai_id}/transfers",
        params={"status": "pending"},
    )
    assert response.status_code == 400
    detail = response.json()["detail"]
    for name in ("PENDING", "PAID", "FAILED", "CANCELLED"):
        assert name in detail


def test_list_transfers_returns_404_when_the_customer_is_missing(client: TestClient) -> None:
    response = client.get("/customers/999999/transfers")
    assert response.status_code == 404
    assert response.json()["detail"] == "customer not found"


def test_list_transfers_is_empty_when_the_customer_has_none(
    client: TestClient,
    books: Books,
) -> None:
    response = client.get(f"/customers/{books.rudo_id}/transfers")
    assert response.status_code == 200
    assert response.json() == []


def test_web_ui_is_served() -> None:
    with TestClient(app) as test_client:
        page = test_client.get("/")
        assert page.status_code == 200
        assert "Send money" in page.text
        assert "/static/app.js" in page.text

        css = test_client.get("/static/styles.css")
        assert css.status_code == 200
        assert "text/css" in css.headers["content-type"]

        script = test_client.get("/static/app.js")
        assert script.status_code == 200
        assert "previewQuote" in script.text


def test_customer_and_recipient_lists(client: TestClient, books: Books) -> None:
    customers = client.get("/customers")
    assert customers.status_code == 200
    assert [row["fullName"] for row in customers.json()] == ["Tendai Moyo", "Rudo Ndlovu"]

    recipients = client.get(f"/customers/{books.tendai_id}/recipients")
    assert recipients.status_code == 200
    body = recipients.json()
    assert len(body) == 1
    assert body[0]["fullName"] == "Grace Moyo"
    assert body[0]["accountNumber"] == "0774111001"
    assert body[0]["bankOrWallet"] == "EcoCash"

    missing = client.get("/customers/999999/recipients")
    assert missing.status_code == 404
    assert missing.json()["detail"] == "customer not found"
