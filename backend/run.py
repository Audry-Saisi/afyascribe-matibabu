"""
Start AfyaScribe.

    python run.py

Then open:
  * On this laptop:   http://localhost:5000
  * On a phone (same Wi-Fi):  https://<laptop-IP>:5443   (accept the security warning once -
    phones only allow the microphone on HTTPS pages)
"""
import socket
import ssl
import threading

from werkzeug.serving import make_server

from afyascribe import config, create_app


def lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))   # no packet is sent; just picks the Wi-Fi interface
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


class _LazyHandshakeContext(ssl.SSLContext):
    """
    Do the TLS handshake in the worker thread (on first read), not inside accept().
    Otherwise ONE phone connection that opens but stays silent (phones do this to
    pre-connect) blocks every other request -> "Cannot reach the AfyaScribe server".
    """
    def wrap_socket(self, sock, *args, **kwargs):
        kwargs["do_handshake_on_connect"] = False
        return super().wrap_socket(sock, *args, **kwargs)


def https_context():
    """Self-signed certificate kept in backend/data so the phone only warns once."""
    cert, key = config.DATA_DIR / "cert.pem", config.DATA_DIR / "key.pem"
    if not cert.exists() or not key.exists():
        from werkzeug.serving import generate_adhoc_ssl_pair
        c, k = generate_adhoc_ssl_pair(cn="afyascribe.local")
        from cryptography.hazmat.primitives import serialization
        cert.write_bytes(c.public_bytes(serialization.Encoding.PEM))
        key.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                        serialization.NoEncryption()))
    return str(cert), str(key)


def warm_up_whisper():
    """Load the local Whisper models in the background so the FIRST recording is not slow."""
    from afyascribe import transcription
    for size in dict.fromkeys([config.WHISPER_LIVE_MODEL, config.WHISPER_MODEL]):
        try:
            transcription._get_model(size)
            print(f"  Whisper '{size}' model loaded - ready to transcribe.", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"  (Whisper '{size}' not loaded yet: {e})", flush=True)


def already_running(port: int) -> bool:
    """Windows lets two programs share a port silently - so check first."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def main():
    if already_running(config.PORT):
        print("\n" + "!" * 64)
        print(f"  AfyaScribe is ALREADY RUNNING on port {config.PORT}.")
        print("  Close the other AfyaScribe window first (or press Ctrl+C in it),")
        print("  then start it again. Running two copies causes errors.")
        print("!" * 64 + "\n")
        raise SystemExit(1)
    app = create_app()
    threading.Thread(target=warm_up_whisper, daemon=True).start()
    ip = lan_ip()
    engine = "OFFLINE rules engine (no API key)" if config.OFFLINE_MODE else f"Claude ({config.ANTHROPIC_MODEL})"
    print("\n" + "=" * 64)
    print(f"  {config.APP_NAME} - {config.APP_TAGLINE}")
    print(f"  Note engine : {engine}")
    if config.ANTHROPIC_KEY_PROBLEM:
        print(f"  !! KEY PROBLEM: {config.ANTHROPIC_KEY_PROBLEM}")
    print(f"  Whisper     : local '{config.WHISPER_MODEL}' model (offline)")
    print(f"  Laptop      : http://localhost:{config.PORT}")
    if config.ENABLE_HTTPS:
        print(f"  Phone       : https://{ip}:{config.HTTPS_PORT}   (same Wi-Fi; accept the warning)")
    print(f"  Database    : {config.DB_PATH}")
    print("  Stop        : press Ctrl + C")
    print("=" * 64 + "\n", flush=True)

    if config.ENABLE_HTTPS:
        try:
            cert, key = https_context()
            ctx = _LazyHandshakeContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(cert, key)
            https = make_server(config.HOST, config.HTTPS_PORT, app, threaded=True, ssl_context=ctx)
            https.timeout = None
            _orig_get_request = https.get_request

            def get_request():
                conn, addr = _orig_get_request()
                conn.settimeout(60)        # a silent client is dropped after 60 s instead of holding a thread forever
                return conn, addr

            https.get_request = get_request
            threading.Thread(target=https.serve_forever, daemon=True).start()
        except Exception as e:  # noqa: BLE001
            print(f"  (HTTPS for phones not started: {e})")

    http = make_server(config.HOST, config.PORT, app, threaded=True)
    try:
        http.serve_forever()
    except KeyboardInterrupt:
        print("\nAfyaScribe stopped.")


if __name__ == "__main__":
    main()
