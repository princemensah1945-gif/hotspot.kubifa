"""Shared authentication primitives.

Ports (Protocols) live next to their adapters so a context can depend on the
port only:

    TokenIssuer / JwtTokenIssuer          - mint admin JWTs
    TokenVerifier / JwtTokenVerifier      - validate admin JWTs
    PasswordHasher / Argon2PasswordHasher - hash & constant-time verify
    RefreshTokenStore / RedisRefreshTokenStore - server-side refresh state
"""
