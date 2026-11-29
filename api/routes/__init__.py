"""API routes. `api_router` aggregates every resource router; `main.py` mounts it
under the API prefix."""

from fastapi import APIRouter

from routes import auth, images, notes, teams

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(teams.router)
api_router.include_router(notes.router)
api_router.include_router(images.router)
