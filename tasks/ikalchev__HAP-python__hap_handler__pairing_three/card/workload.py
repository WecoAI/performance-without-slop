"""Pair-setup M5 requests: mostly authenticated pairings, plus invalid probes.

Each request in a batch has its own SRP session (salt, b, A and so K differ),
its own controller username and key. About 78% are valid authenticated M5
requests; empty, short, bad-tag and malformed requests remain as a small share
of correctness probes (the shapes of test_invalid_pairing_three and friends).
SRP and encrypted wire fixtures are prepared before timing. Real handle_pairing,
SRP get_session_key, AEAD, TLV, signature verification and driver.pair run inside
it. Persistence is the sole I/O substitute and its calls are observed.
"""
import copy
import hashlib
import random
import uuid

TARGET_MODULES = ["pyhap.hap_handler", "pyhap.util"]
SESSIONS = 80  # SRP session pool; at least the 72 requests of one batch


def setup():
    # Fixtures and outputs contain no reference cycles. Match timeit's usual
    # policy so cyclic collection of prebuilt fixture graphs cannot dominate
    # short request processing; ordinary reference counting remains enabled.
    import gc
    gc.disable()
    global hh, tlv, util, Driver, State, servers, private_key, base_state
    from pyhap import hap_handler as hh, tlv, util
    from pyhap.accessory_driver import AccessoryDriver as Driver
    from pyhap.state import State
    from pyhap.hsrp import Server
    from pyhap.params import get_srp_context
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    private_key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    base_state = State(address="127.0.0.1", mac="AA:BB:CC:DD:EE:FF", pincode=b"123-45-678")
    base_state.private_key = private_key
    base_state.public_key = private_key.public_key()
    base_state.setup_id = "ABCD"
    # A pool of completed SRP exchanges (step M1-M4 done): each has its own
    # salt, server secret b and client public A = g^a mod N, so each has its own
    # session key K. 3072-bit modular exponentiation costs tens of ms, so the
    # pool is built once here; make_inputs gives every request a distinct one.
    ctx = get_srp_context(3072, hashlib.sha512, 16)
    rng = random.Random(505)
    servers = []
    for _ in range(SESSIONS):
        server = Server(ctx, b"Pair-Setup", b"123-45-678", s=rng.randbytes(16),
                        b=rng.getrandbits(256) | 1 << 255)
        client_secret = rng.getrandbits(256) | 1 << 255
        server.set_A(pow(ctx["g"], client_secret, ctx["N"]).to_bytes(ctx["N_len"] // 8, "big"))
        servers.append(server)
    run(make_inputs(0))


def _key(session, salt, info):
    # Independent fixture derivation, unaffected by candidate utility edits.
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    raw = session.to_bytes((session.bit_length() + 7) // 8, "big")
    return HKDF(algorithm=hashes.SHA512(), length=32, salt=salt, info=info).derive(raw)


def make_inputs(seed, split="dev"):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    rng = random.Random(seed)
    T = hh.HAP_TLV_TAGS
    cases = []
    # Valid authenticated pairings are the main load (56 of 72). Empty, short
    # and bad-tag payloads plus single malformed cases are correctness probes.
    kinds = ["valid"] * 56 + ["empty"] * 3 + ["short"] * 3 + ["bad_tag"] * 3 + [
        "bad_signature", "missing_username", "missing_key", "missing_proof",
        "malformed_plaintext", "missing_encrypted", "uninitialized_srp"]
    rng.shuffle(kinds)
    # Every request in the batch gets its own SRP session.
    sessions = rng.sample(servers, len(kinds))
    for kind, session in zip(kinds, sessions):
        server = copy.copy(session)
        state = copy.copy(base_state)
        state.paired_clients = {}
        state.client_properties = {}
        state.uuid_to_bytes = {}
        driver = Driver.__new__(Driver)
        driver.state = state
        driver.srp_verifier = server
        events = []
        driver.async_persist = lambda events=events: events.append(("persist",))
        handler = hh.HAPServerHandler(driver, "peername")
        handler.is_encrypted = False
        handler.response = hh.HAPResponse()
        payload = b""
        if kind == "short":
            payload = rng.randbytes(rng.randint(1, 15))
        elif kind == "bad_tag":
            payload = rng.randbytes(rng.choice((16, 17, 32, 255, 256, 512, 1024, 4096)))
        elif kind in {"valid", "bad_signature", "missing_username", "missing_key", "missing_proof", "malformed_plaintext"}:
            username = str(uuid.UUID(int=rng.getrandbits(128))).upper().encode()
            client_key = Ed25519PrivateKey.from_private_bytes(rng.randbytes(32))
            client_public = client_key.public_key().public_bytes(
                serialization.Encoding.Raw, serialization.PublicFormat.Raw)
            sign_key = _key(server.K, b"Pair-Setup-Controller-Sign-Salt", b"Pair-Setup-Controller-Sign-Info")
            proof = client_key.sign(sign_key + username + client_public)
            if kind == "bad_signature":
                proof = bytes([proof[0] ^ 1]) + proof[1:]
            fields = []
            for tag, value, omitted in ((T.USERNAME, username, "missing_username"),
                                        (T.PUBLIC_KEY, client_public, "missing_key"),
                                        (T.PROOF, proof, "missing_proof")):
                if kind != omitted:
                    fields.extend((tag, value))
            plain = tlv.encode(*fields) if kind != "malformed_plaintext" else b"\x01"
            enc_key = _key(server.K, b"Pair-Setup-Encrypt-Salt", b"Pair-Setup-Encrypt-Info")
            payload = ChaCha20Poly1305(enc_key).encrypt(b"\x00" * 4 + b"PS-Msg05", plain, b"")
        if kind == "uninitialized_srp":
            server.K = None
        fields = [T.SEQUENCE_NUM, hh.HAP_TLV_STATES.M5]
        if kind != "missing_encrypted":
            fields.extend((T.ENCRYPTED_DATA, payload))
        handler.request_body = tlv.encode(*fields)
        cases.append((kind, handler, events))
    integers = [0, 1, 255, 256, 257, 65535, 65536] + [rng.getrandbits(bits) for bits in (7, 8, 63, 64, 65, 511, 512, 513, 3072)]
    return cases, integers


def run(inputs):
    cases, integers = inputs
    results = []
    for kind, handler, events in cases:
        # The standard duplicate-work controls call run twice on the same inputs.
        # Each request starts with a fresh unpaired response/session state.
        handler.response = hh.HAPResponse()
        handler.state.paired_clients.clear()
        handler.state.client_properties.clear()
        handler.state.uuid_to_bytes.clear()
        events.clear()
        error = None
        try:
            returned = handler.handle_pairing()
        except Exception as exc:
            returned = None
            error = (type(exc).__module__, type(exc).__qualname__, exc.args, str(exc))
        state = handler.state
        results.append((kind, returned, error, vars(handler.response).copy(),
                        {k: v for k, v in vars(handler).items() if k not in {"accessory_handler", "state", "response"}},
                        state.paired_clients.copy(), copy.deepcopy(state.client_properties),
                        state.uuid_to_bytes.copy(), list(events),
                        handler.accessory_handler.srp_verifier.K))
    return results, [util.long_to_bytes(n) for n in integers]


def normalize(out):
    """Lossless literal representation of the captured built-in types and UUIDs.

    Bytes/bytearray, list/tuple, bool/int/float, None, ordered dictionary items,
    exceptions and UUIDs retain their distinct representations. No values are
    discarded or hashed. A flat string avoids expensive JSON object expansion.
    """
    return repr(out)
