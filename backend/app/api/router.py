from fastapi import APIRouter
from app.api.routes import auth, public, admin

api_router = APIRouter()

api_router.include_router(auth.router, tags=["auth"], prefix="/admin/auth")
api_router.include_router(public.router, tags=["public"])
api_router.include_router(admin.router, tags=["admin"], prefix="/admin")
