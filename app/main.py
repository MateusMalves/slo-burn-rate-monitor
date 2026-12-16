from fastapi import FastAPI

from app.api import router

app = FastAPI(
    title="SLO Burn Rate Monitor",
    description="Multi-window burn-rate alerting over ingested SLI events.",
    version="0.1.0",
)
app.include_router(router)
