import hashlib
import secrets
from typing import Literal, Optional
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from .db import get_db
from .models import User

router = APIRouter()

CITY_COORDS = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}

def hash_password(pw: str) -> str:
    return hashlib.sha256(pw.encode("utf-8")).hexdigest()

class SignupReq(BaseModel):
    email: str
    password: str
    city: str = "Pune"
    address: str = "Pune, Maharashtra"
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] = "veg"
    allergens: list[str] = Field(default_factory=list)
    budget: int = 500

class LoginReq(BaseModel):
    email: str
    password: str

class EvalTokenReq(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str = "Pune"
    budget: int = 500

@router.post("/api/auth/signup")
def signup(req: SignupReq, db: Session = Depends(get_db)):
    if db.query(User).filter(User.email == req.email).first():
        raise HTTPException(status_code=400, detail="Email already registered")
    lat, lng = CITY_COORDS.get(req.city, (18.5204, 73.8567))
    user = User(
        id=f"u_{secrets.token_hex(6)}",
        email=req.email,
        password_hash=hash_password(req.password),
        token=f"tg_{secrets.token_hex(16)}",
        city=req.city,
        address=req.address,
        lat=lat,
        lng=lng,
        diet=req.diet,
        allergens=[a.lower().strip() for a in req.allergens],
        budget=req.budget,
    )
    db.add(user)
    db.commit()
    return {"user_id": user.id, "token": user.token, "profile": serialize_user(user)}

@router.post("/api/auth/login")
def login(req: LoginReq, db: Session = Depends(get_db)):
    user = db.query(User).filter(
        User.email == req.email,
        User.password_hash == hash_password(req.password),
    ).first()
    if not user:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return {"user_id": user.id, "token": user.token, "profile": serialize_user(user)}

@router.post("/api/eval/token")
def create_eval_token(req: EvalTokenReq, db: Session = Depends(get_db)):
    uid = f"eval_{secrets.token_hex(6)}"
    lat, lng = CITY_COORDS.get(req.city, (18.5204, 73.8567))
    user = User(
        id=uid,
        email=f"{uid}@eval.twiggy.local",
        password_hash=hash_password(secrets.token_hex(12)),
        token=f"mcp_eval_{secrets.token_hex(18)}",
        city=req.city,
        address=f"{req.city} Central",
        lat=lat,
        lng=lng,
        diet=req.diet,
        allergens=[a.lower().strip() for a in req.allergens],
        budget=req.budget,
        is_eval_user=True,
    )
    db.add(user)
    db.commit()
    return {"token": user.token}

def serialize_user(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "city": user.city,
        "address": user.address,
        "diet": user.diet,
        "allergens": user.allergens or [],
        "budget": user.budget,
    }

def get_current_user(
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing Bearer token")
    token = authorization.split(" ", 1)[1].strip()
    user = db.query(User).filter(User.token == token).first()
    if not user:
        raise HTTPException(status_code=401, detail="Invalid Bearer token")
    return user