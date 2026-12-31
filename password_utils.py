"""应用账号密码哈希与校验工具。"""

import hashlib
import hmac
import secrets

ALGORITHM = "pbkdf2_sha256"
ITERATIONS = 120000


def hash_password(password):
    """使用 PBKDF2-HMAC-SHA256 生成带随机盐的密码哈希。"""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt),
        ITERATIONS,
    ).hex()
    return f"{ALGORITHM}${ITERATIONS}${salt}${digest}"


def verify_password(password, stored_hash):
    """校验明文密码是否与存储的哈希匹配。"""
    if not stored_hash:
        return False
    try:
        algorithm, iterations, salt, digest = stored_hash.split("$")
        if algorithm != ALGORITHM:
            return False
        calculated = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt),
            int(iterations),
        ).hex()
        return hmac.compare_digest(calculated, digest)
    except (ValueError, TypeError):
        return False
