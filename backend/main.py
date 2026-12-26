"""Tidy Matter backend: the API the web app calls. Every endpoint lives in verdikt/ and needs sign-in.

Run (from this folder): uvicorn main:app --port 8000
"""
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from verdikt.config import settings as verdikt_settings
from verdikt.api import router as verdikt_router
from verdikt.cases import router as verdikt_cases_router
from verdikt.documents import router as verdikt_documents_router
from verdikt.intake_api import router as verdikt_intake_router
from verdikt.strategy_api import router as verdikt_strategy_router
from verdikt.messages_api import router as verdikt_messages_router
from verdikt.forms_api import router as verdikt_forms_router
from verdikt.followup_api import router as verdikt_followup_router
from verdikt.filing import router as verdikt_filing_router
from verdikt.team_api import router as verdikt_team_router
from verdikt.research_api import router as verdikt_research_router

# Fail closed: refuse to start without the settings that login checks need.
verdikt_settings()

app = FastAPI()

# The browser reaches the backend only through our own frontend, so only our
# own site may call it directly. Add the production address when deploying.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in os.getenv("FRONTEND_ORIGINS", "http://localhost:3000").split(",")],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(verdikt_router)
app.include_router(verdikt_cases_router)
app.include_router(verdikt_documents_router)
app.include_router(verdikt_intake_router)
app.include_router(verdikt_strategy_router)
app.include_router(verdikt_messages_router)
app.include_router(verdikt_forms_router)
app.include_router(verdikt_followup_router)
app.include_router(verdikt_filing_router)
app.include_router(verdikt_team_router)
app.include_router(verdikt_research_router)
