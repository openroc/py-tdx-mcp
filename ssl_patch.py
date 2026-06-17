import ssl
import os

_orig = ssl.SSLContext._load_windows_store_certs

def _patched(self, storename, purpose=None):
    try:
        return _orig(self, storename, purpose)
    except ssl.SSLError:
        cert_file = os.environ.get("SSL_CERT_FILE") or os.path.join(os.environ.get("TEMP", "/tmp"), "cacert.pem")
        if os.path.exists(cert_file):
            self.load_verify_locations(cafile=cert_file)

ssl.SSLContext._load_windows_store_certs = _patched
