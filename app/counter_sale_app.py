"""Standalone counter-sale HTTP app (:8798) — cash, credit, special, backorder."""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.responses import RedirectResponse

from app.routers.counter_sale import router as counter_sale_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

app = FastAPI(title="KCW Counter Sale", docs_url="/docs", redoc_url=None)
app.include_router(counter_sale_router)


@app.get("/")
def root():
    return RedirectResponse(url="/sale-cash/", status_code=307)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "kcw-counter-sale",
        "includes": ["sale-cash", "sale-credit", "sale-special", "sale-backorder"],
    }
