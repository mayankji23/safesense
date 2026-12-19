from pydantic import BaseModel, EmailStr
from typing import Optional, Dict, Any, List

class UserBase(BaseModel):
    name: str
    email: EmailStr
    role: str = "user"

class UserCreate(BaseModel):
    # No `role` field on purpose: the server always assigns "user" at
    # signup (see routes/auth.py). Accepting a client-supplied role
    # would let anyone self-register as admin.
    name: str
    email: EmailStr
    password: str

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class UserResponse(UserBase):
    id: str
    created_at: str

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse
