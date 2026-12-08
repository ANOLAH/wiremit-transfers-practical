"""Wiremit transfer API and the send-money page.

Run it with the database URL in the environment:

    uvicorn app.main:app --reload

Tables come from db/schema.sql. This module does not create them.
The page at ``/`` is static/index.html. Its CSS and JavaScript are under ``/static``.
"""

from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db import get_db
from app.fee import calculate_total
from app.models import TRANSFER_STATUSES, Customer, Recipient, Transfer
from app.schemas import CustomerOut, RecipientOut, TransferCreate, TransferOut

app = FastAPI(
    title="Wiremit Transfers",
    summary="Create, view, and cancel USD transfers.",
)

Db = Annotated[Session, Depends(get_db)]


def _validation_detail(exc: RequestValidationError) -> str:
    """One sentence the UI can show for a bad request body or query."""
    parts: list[str] = []
    for item in exc.errors():
        field = ".".join(str(part) for part in item["loc"] if part != "body")
        message = item["msg"].removeprefix("Value error, ")
        parts.append(f"{field}: {message}" if field else message)
    return "; ".join(parts) or "invalid request"


@app.exception_handler(RequestValidationError)
def invalid_request(_request: object, exc: RequestValidationError) -> JSONResponse:
    # The brief asks for 400 on validation failures. FastAPI's default is 422.
    return JSONResponse(status_code=400, content={"detail": _validation_detail(exc)})


@app.get("/health")
def health(db: Db) -> dict[str, str]:
    """200 when PostgreSQL answers a trivial query, 503 when it does not."""
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        reason = str(getattr(exc, "orig", exc)).splitlines()[0]
        raise HTTPException(
            status_code=503,
            detail=f"database unavailable: {reason}",
        ) from exc
    return {"status": "ok"}


@app.post("/transfers", status_code=201, response_model=TransferOut)
def create_transfer(body: TransferCreate, db: Db) -> Transfer:
    """Save a PENDING transfer. A bad customer, recipient, or amount is 400.

    A missing customer is 400 here because the id is part of the request
    being validated. Listing that customer's transfers is 404 instead:
    there the id is the resource address.
    """
    try:
        fee, total = calculate_total(body.amount)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if db.get(Customer, body.customer_id) is None:
        raise HTTPException(status_code=400, detail="customer not found")

    recipient = db.get(Recipient, body.recipient_id)
    if recipient is None:
        raise HTTPException(status_code=400, detail="recipient not found")
    if recipient.customer_id != body.customer_id:
        raise HTTPException(
            status_code=400,
            detail="recipient does not belong to this customer",
        )

    transfer = Transfer(
        customer_id=body.customer_id,
        recipient_id=body.recipient_id,
        amount=body.amount,
        fee=fee,
        total=total,
        status="PENDING",
    )
    db.add(transfer)
    db.commit()
    db.refresh(transfer)
    return transfer


@app.get("/transfers/{transfer_id}", response_model=TransferOut)
def get_transfer(transfer_id: int, db: Db) -> Transfer:
    """Return one transfer, or 404 when the id is unknown."""
    transfer = db.get(Transfer, transfer_id)
    if transfer is None:
        raise HTTPException(status_code=404, detail="transfer not found")
    return transfer


@app.patch("/transfers/{transfer_id}/cancel", status_code=200, response_model=TransferOut)
def cancel_transfer(transfer_id: int, db: Db) -> Transfer:
    """Set a PENDING transfer to CANCELLED.

    404 when the id does not exist. 409 when the transfer exists but
    is already PAID, FAILED, or CANCELLED.
    """
    transfer = db.get(Transfer, transfer_id)
    if transfer is None:
        raise HTTPException(status_code=404, detail="transfer not found")
    if transfer.status != "PENDING":
        raise HTTPException(
            status_code=409,
            detail=(
                "only a PENDING transfer can be cancelled; "
                f"this transfer is {transfer.status}"
            ),
        )

    transfer.status = "CANCELLED"
    db.commit()
    db.refresh(transfer)
    return transfer


@app.get("/customers/{customer_id}/transfers", response_model=list[TransferOut])
def list_customer_transfers(
    customer_id: int,
    db: Db,
    status: str | None = None,
) -> list[Transfer]:
    """Newest transfers first. ``?status=`` is optional.

    An unknown customer is 404. An unknown status word is 400.
    ``pending`` is rejected: the stored values are uppercase, matching
    the check constraint in schema.sql.
    """
    if db.get(Customer, customer_id) is None:
        raise HTTPException(status_code=404, detail="customer not found")

    chosen: str | None = None
    if status is not None:
        chosen = status.strip()
        if chosen not in TRANSFER_STATUSES:
            allowed = ", ".join(TRANSFER_STATUSES)
            raise HTTPException(
                status_code=400,
                detail=f"status must be one of {allowed}",
            )

    query = select(Transfer).where(Transfer.customer_id == customer_id)
    if chosen is not None:
        query = query.where(Transfer.status == chosen)
    # id breaks ties when two rows share a created_at (same transaction).
    query = query.order_by(Transfer.created_at.desc(), Transfer.id.desc())
    return list(db.scalars(query).all())


@app.get("/customers", response_model=list[CustomerOut])
def list_customers(db: Db) -> list[Customer]:
    """Every customer, oldest id first, for the send-money dropdown."""
    return list(db.scalars(select(Customer).order_by(Customer.id)).all())


@app.get("/customers/{customer_id}/recipients", response_model=list[RecipientOut])
def list_recipients(customer_id: int, db: Db) -> list[Recipient]:
    """Saved payout destinations for one customer. 404 if the customer is unknown."""
    if db.get(Customer, customer_id) is None:
        raise HTTPException(status_code=404, detail="customer not found")
    rows = db.scalars(
        select(Recipient)
        .where(Recipient.customer_id == customer_id)
        .order_by(Recipient.id)
    ).all()
    return list(rows)


STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@app.get("/", include_in_schema=False)
def home() -> FileResponse:
    """The send-money page."""
    return FileResponse(
        STATIC_DIR / "index.html",
        headers={"Cache-Control": "no-cache"},
    )


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
