"""Post-quantum signature wrapper.

Preference order:
  1. pqcrypto (PQClean bindings) Falcon-padded-512 -- Falcon-512 with
     constant-length signatures, which keeps the embedded payload fixed-size.
  2. pqcrypto plain falcon_512 (variable-length signatures).
  3. liboqs-python Falcon-512.
  4. Ed25519 via `cryptography` (classical stand-in, clearly flagged).

The module reports which backend actually loaded via SCHEME_NAME / IS_PQC.
"""

from __future__ import annotations

SCHEME_NAME = None
IS_PQC = False
SIGNATURE_SIZE = None
PUBLIC_KEY_SIZE = None
SECRET_KEY_SIZE = None

_backend = None

try:
    from pqcrypto.sign import falcon_padded_512 as _falcon

    _backend = "pqcrypto"
    SCHEME_NAME = "Falcon-padded-512 (pqcrypto/PQClean)"
    IS_PQC = True
    SIGNATURE_SIZE = _falcon.SIGNATURE_SIZE
    PUBLIC_KEY_SIZE = _falcon.PUBLIC_KEY_SIZE
    SECRET_KEY_SIZE = _falcon.SECRET_KEY_SIZE

    def generate_keypair() -> tuple[bytes, bytes]:
        return _falcon.generate_keypair()

    def sign(secret_key: bytes, message: bytes) -> bytes:
        return _falcon.sign(secret_key, message)

    def verify(public_key: bytes, message: bytes, signature: bytes) -> bool:
        try:
            return bool(_falcon.verify(public_key, message, signature))
        except Exception:
            return False

except ImportError:  # pragma: no cover - exercised only when pqcrypto absent
    try:
        import oqs as _oqs

        _backend = "liboqs"
        SCHEME_NAME = "Falcon-512 (liboqs)"
        IS_PQC = True
        _details = _oqs.Signature("Falcon-512").details
        SIGNATURE_SIZE = _details["max_length_signature"]
        PUBLIC_KEY_SIZE = _details["length_public_key"]
        SECRET_KEY_SIZE = _details["length_secret_key"]

        def generate_keypair() -> tuple[bytes, bytes]:
            signer = _oqs.Signature("Falcon-512")
            pk = signer.generate_keypair()
            return pk, signer.export_secret_key()

        def sign(secret_key: bytes, message: bytes) -> bytes:
            with _oqs.Signature("Falcon-512", secret_key) as signer:
                return signer.sign(message)

        def verify(public_key: bytes, message: bytes, signature: bytes) -> bool:
            with _oqs.Signature("Falcon-512") as verifier:
                try:
                    return verifier.verify(message, signature, public_key)
                except Exception:
                    return False

    except ImportError:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import (
            Ed25519PrivateKey,
            Ed25519PublicKey,
        )

        _backend = "ed25519-stub"
        SCHEME_NAME = "Ed25519 (classical STUB - NOT post-quantum)"
        IS_PQC = False
        SIGNATURE_SIZE = 64
        PUBLIC_KEY_SIZE = 32
        SECRET_KEY_SIZE = 32

        def generate_keypair() -> tuple[bytes, bytes]:
            sk = Ed25519PrivateKey.generate()
            return (
                sk.public_key().public_bytes_raw(),
                sk.private_bytes_raw(),
            )

        def sign(secret_key: bytes, message: bytes) -> bytes:
            return Ed25519PrivateKey.from_private_bytes(secret_key).sign(message)

        def verify(public_key: bytes, message: bytes, signature: bytes) -> bool:
            try:
                Ed25519PublicKey.from_public_bytes(public_key).verify(
                    signature, message
                )
                return True
            except Exception:
                return False


def info() -> dict:
    return {
        "backend": _backend,
        "scheme": SCHEME_NAME,
        "is_pqc": IS_PQC,
        "signature_size": SIGNATURE_SIZE,
        "public_key_size": PUBLIC_KEY_SIZE,
        "secret_key_size": SECRET_KEY_SIZE,
    }
