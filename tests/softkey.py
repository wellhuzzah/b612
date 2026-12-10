"""A software passkey for tests: makes and answers WebAuthn requests the way a phone does
(a P-256 key, "none" attestation), so the server's real checks run against it."""
import base64
import hashlib
import json
import os
import struct

import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

BITWARDEN = bytes.fromhex("d548826e79b4db40a3d811116f7e8349")


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


class SoftKey:
    def __init__(self, rp_id: str, origin: str, aaguid: bytes = BITWARDEN):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.cred_id = os.urandom(16)
        self.rp_id, self.origin, self.aaguid = rp_id, origin, aaguid
        self.user_handle = None

    def _cose(self) -> bytes:
        n = self.key.public_key().public_numbers()
        return cbor2.dumps({1: 2, 3: -7, -1: 1, -2: n.x.to_bytes(32, "big"), -3: n.y.to_bytes(32, "big")})

    def _client(self, kind: str, challenge: str, origin: str | None) -> bytes:
        return json.dumps({"type": kind, "challenge": challenge, "origin": origin or self.origin, "crossOrigin": False}).encode()

    def create(self, options: dict, origin: str | None = None) -> dict:
        self.user_handle = options["user"]["id"]
        client = self._client("webauthn.create", options["challenge"], origin)
        flags = 0x01 | 0x04 | 0x40  # user present, user verified, credential data included
        auth = (
            hashlib.sha256(self.rp_id.encode()).digest() + bytes([flags]) + struct.pack(">I", 0)
            + self.aaguid + struct.pack(">H", len(self.cred_id)) + self.cred_id + self._cose()
        )
        attestation = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth})
        return {
            "id": b64u(self.cred_id), "rawId": b64u(self.cred_id), "type": "public-key",
            "response": {"clientDataJSON": b64u(client), "attestationObject": b64u(attestation), "transports": ["internal"]},
            "clientExtensionResults": {}, "authenticatorAttachment": "platform",
        }

    def get(self, options: dict, origin: str | None = None, verified: bool = True, user_handle: str | None = None) -> dict:
        client = self._client("webauthn.get", options["challenge"], origin)
        flags = 0x01 | (0x04 if verified else 0)
        auth = hashlib.sha256(self.rp_id.encode()).digest() + bytes([flags]) + struct.pack(">I", 0)
        signature = self.key.sign(auth + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        return {
            "id": b64u(self.cred_id), "rawId": b64u(self.cred_id), "type": "public-key",
            "response": {
                "clientDataJSON": b64u(client), "authenticatorData": b64u(auth), "signature": b64u(signature),
                "userHandle": user_handle or self.user_handle,
            },
            "clientExtensionResults": {}, "authenticatorAttachment": "platform",
        }
