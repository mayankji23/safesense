from fastapi import APIRouter, HTTPException, status, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from datetime import datetime, timedelta, timezone
from jose import jwt, JWTError
from passlib.context import CryptContext
import uuid
import logging

from app.config import settings
from app.database import db_manager, in_memory_db
from app.models.user import UserCreate, UserLogin, UserResponse, TokenResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["Authentication"])
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
bearer_scheme = HTTPBearer(auto_error=True)

def verify_password(plain_password, hashed_password):
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password):
    return pwd_context.hash(password)

def create_access_token(data: dict):
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)

@router.post("/signup", response_model=TokenResponse)
async def signup(user_in: UserCreate):
    # Check existing user
    if db_manager.use_memory_fallback:
        existing = next((u for u in in_memory_db["users"] if u["email"] == user_in.email), None)
    else:
        existing = await db_manager.db.users.find_one({"email": user_in.email})

    if existing:
        raise HTTPException(status_code=400, detail="User with this email already exists.")

    user_id = f"usr_{uuid.uuid4().hex[:8]}"
    hashed_pwd = get_password_hash(user_in.password)
    now_iso = datetime.now(timezone.utc).isoformat()

    # Role is never taken from the client: public signup always creates a
    # plain "user". Admin accounts come only from the demo seed or direct
    # database access — otherwise anyone could self-register as admin.
    role = "user"

    user_dict = {
        "id": user_id,
        "name": user_in.name,
        "email": user_in.email,
        "password_hash": hashed_pwd,
        "role": role,
        "created_at": now_iso
    }

    if db_manager.use_memory_fallback:
        in_memory_db["users"].append(user_dict)
    else:
        await db_manager.db.users.insert_one(user_dict)

    user_resp = UserResponse(id=user_id, name=user_in.name, email=user_in.email, role=role, created_at=now_iso)
    token = create_access_token({"sub": user_id, "email": user_in.email, "role": role})

    return TokenResponse(access_token=token, token_type="bearer", user=user_resp)

@router.post("/login", response_model=TokenResponse)
async def login(credentials: UserLogin):
    if db_manager.use_memory_fallback:
        user = next((u for u in in_memory_db["users"] if u["email"] == credentials.email), None)
    else:
        user = await db_manager.db.users.find_one({"email": credentials.email})

    if not user or not verify_password(credentials.password, user["password_hash"]):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")

    user_id = str(user.get("_id", user.get("id")))
    user_resp = UserResponse(
        id=user_id,
        name=user["name"],
        email=user["email"],
        role=user.get("role", "user"),
        created_at=user.get("created_at", datetime.now(timezone.utc).isoformat())
    )
    token = create_access_token({"sub": user_id, "email": user["email"], "role": user_resp.role})

    return TokenResponse(access_token=token, token_type="bearer", user=user_resp)


# ─── Auth dependencies (protect routes with Depends(get_current_user)) ───

async def _lookup_user(user_id: str):
    """Find a user by id in MongoDB or the in-memory fallback."""
    if db_manager.use_memory_fallback:
        return next((u for u in in_memory_db["users"] if u.get("id") == user_id), None)
    try:
        query = {"$or": [{"id": user_id}]}
        try:
            from bson import ObjectId
            query["$or"].append({"_id": ObjectId(user_id)})
        except Exception:
            pass
        return await db_manager.db.users.find_one(query)
    except Exception as e:
        logger.warning(f"User lookup failed: {e}")
        return None


async def get_user_from_token(token: str):
    """Validate a JWT and return the user dict, or None if invalid/expired."""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        user_id = payload.get("sub")
        if not user_id:
            return None
        return await _lookup_user(user_id)
    except JWTError:
        return None


def _public_user(user: dict) -> dict:
    return {
        "id": str(user.get("_id", user.get("id"))),
        "name": user.get("name"),
        "email": user.get("email"),
        "role": user.get("role", "user"),
    }


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
) -> dict:
    """Route dependency: rejects requests without a valid Bearer token."""
    user = await get_user_from_token(credentials.credentials)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return _public_user(user)


async def require_admin(user: dict = Depends(get_current_user)) -> dict:
    """Route dependency: only users with role 'admin' pass."""
    if user.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin role required.",
        )
    return user
