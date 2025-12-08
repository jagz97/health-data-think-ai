"""
JWT Authentication Middleware.

This module provides authentication utilities for the FastAPI application:
    - Password hashing and verification using bcrypt
    - JWT token creation and validation
    - FastAPI dependencies for protecting routes

All protected endpoints should use `get_current_user` as a dependency
to ensure only authenticated users can access them.

Usage:
    >>> from app.middleware.auth import get_current_user
    >>> @router.get("/protected")
    >>> async def protected_route(user: User = Depends(get_current_user)):
    ...     return {"user_id": str(user.id)}

Security Notes:
    - JWT secret key should be changed from default in production
    - Tokens expire after ACCESS_TOKEN_EXPIRE_MINUTES (default: 30)
    - Passwords are hashed using bcrypt with automatic salt
"""

from datetime import datetime, timedelta
from uuid import UUID

import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models import User
from app.schemas import TokenData

# Bearer token scheme for extracting JWT from Authorization header
security = HTTPBearer()


# =============================================================================
# Password Utilities
# =============================================================================


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    Verify a plain text password against a bcrypt hash.

    Args:
        plain_password: The password to verify.
        hashed_password: The bcrypt hash to compare against.

    Returns:
        True if password matches, False otherwise.
    """
    return bcrypt.checkpw(
        plain_password.encode("utf-8"),
        hashed_password.encode("utf-8"),
    )


def get_password_hash(password: str) -> str:
    """
    Hash a password using bcrypt.

    Automatically generates a random salt for each password.

    Args:
        password: Plain text password to hash.

    Returns:
        Bcrypt hash string suitable for database storage.
    """
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


# =============================================================================
# JWT Token Utilities
# =============================================================================


def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    """
    Create a JWT access token.

    The token payload includes the provided data plus an expiration time.
    The 'sub' (subject) claim should contain the user ID.

    Args:
        data: Dictionary of claims to include in the token.
              Should include {"sub": user_id} for user identification.
        expires_delta: Optional custom expiration time.
                       Defaults to ACCESS_TOKEN_EXPIRE_MINUTES from settings.

    Returns:
        Encoded JWT token string.

    Example:
        >>> token = create_access_token({"sub": str(user.id)})
    """
    to_encode = data.copy()

    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

    to_encode.update({"exp": expire})

    encoded_jwt = jwt.encode(
        to_encode,
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )

    return encoded_jwt


def decode_access_token(token: str) -> TokenData | None:
    """
    Decode and validate a JWT access token.

    Verifies the signature and expiration, then extracts the user ID
    from the 'sub' claim.

    Args:
        token: JWT token string to decode.

    Returns:
        TokenData with user_id if valid, None if invalid or expired.
    """
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
        )
        user_id: str = payload.get("sub")

        if user_id is None:
            return None

        return TokenData(user_id=UUID(user_id))
    except JWTError:
        return None


# =============================================================================
# FastAPI Authentication Dependencies
# =============================================================================


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> User:
    """
    FastAPI dependency to get the current authenticated user.

    Extracts the JWT from the Authorization header, validates it,
    and returns the corresponding User object from the database.

    Args:
        credentials: Bearer token from Authorization header.
        db: Database session for user lookup.

    Returns:
        User: The authenticated user object.

    Raises:
        HTTPException: 401 if token is invalid or user not found.
        HTTPException: 403 if user account is disabled.

    Example:
        >>> @router.get("/me")
        >>> async def get_me(user: User = Depends(get_current_user)):
        ...     return {"email": user.email}
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    token = credentials.credentials
    token_data = decode_access_token(token)

    if token_data is None:
        raise credentials_exception

    result = await db.execute(select(User).where(User.id == token_data.user_id))
    user = result.scalar_one_or_none()

    if user is None:
        raise credentials_exception

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is disabled",
        )

    return user


async def get_current_active_superuser(
    current_user: User = Depends(get_current_user),
) -> User:
    """
    FastAPI dependency to require superuser privileges.

    Use this dependency for admin-only endpoints.

    Args:
        current_user: The authenticated user (from get_current_user).

    Returns:
        User: The authenticated superuser.

    Raises:
        HTTPException: 403 if user is not a superuser.
    """
    if not current_user.is_superuser:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The user doesn't have enough privileges",
        )
    return current_user


def get_optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(HTTPBearer(auto_error=False)),
    db: AsyncSession = Depends(get_db),
) -> User | None:
    """
    Optionally get the current user if a valid token is provided.

    Unlike get_current_user, this won't raise an exception if no token
    is provided. Useful for endpoints that work for both authenticated
    and anonymous users.

    Note: Currently returns None - async implementation pending.

    Args:
        credentials: Optional Bearer token from Authorization header.
        db: Database session for user lookup.

    Returns:
        User if authenticated, None if no valid token provided.
    """
    if credentials is None:
        return None

    try:
        token_data = decode_access_token(credentials.credentials)
        if token_data is None:
            return None

        # Note: This is sync, would need adjustment for async
        return None  # Placeholder - would need async implementation
    except Exception:
        return None
